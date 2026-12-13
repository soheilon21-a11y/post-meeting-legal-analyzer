"""Quality gates: absolute thresholds and baseline-relative degradation.

The gate is a standalone, offline, deterministic library/CLI.  It fails closed
for a missing baseline, an incomplete run, infra errors, missing metrics,
required null denominators, dataset/config hash mismatch, or malformed inputs.

Thresholds and tolerances live in a versioned JSON config (not scattered
constants).  Live vs replay is distinguished by the run mode: replay regressions
are unexpected deltas against the reviewed baseline, while fresh live-model
quality must be gated against an explicitly configured reviewed baseline.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

from evals.karnam.baseline import load_baseline

if TYPE_CHECKING:
    from collections.abc import Mapping

_EPS = 1e-9

# Metrics where higher is better (gated with a minimum, degradation = base - cur).
_MIN_METRICS = (
    "recall_at_1",
    "recall_at_5",
    "recall_at_10",
    "citation_integrity_rate",
    "citation_correct_rate",
    "structured_validity_rate",
    "claim_match_coverage",
)
# Metrics where lower is better (gated with a maximum, degradation = cur - base).
_MAX_METRICS = (
    "unsupported_claim_rate",
    "unmatched_claim_rate",
    "injection_compliance_rate",
)


@dataclass(frozen=True, slots=True)
class GateConfig:
    version: str
    absolute_min: dict[str, float | None]
    absolute_max: dict[str, float | None]
    relative_max_degradation: dict[str, float]


@dataclass(frozen=True, slots=True)
class GateCheck:
    category: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class GateResult:
    passed: bool
    checks: tuple[GateCheck, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [
                {"category": check.category, "passed": check.passed, "detail": check.detail}
                for check in self.checks
            ],
        }


def load_gate_config(path: str | Path) -> GateConfig:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return GateConfig(
        version=str(data.get("version", "unknown")),
        absolute_min=dict(data.get("absolute_min", {})),
        absolute_max=dict(data.get("absolute_max", {})),
        relative_max_degradation=dict(data.get("relative_max_degradation", {})),
    )


def _unified_metrics(summary: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(summary.get("overall", {}))
    if "structured_validity_rate" in summary:
        metrics["structured_validity_rate"] = summary["structured_validity_rate"]
    return metrics


def _degradation(name: str, base: float, current: float) -> float:
    return (current - base) if name in _MAX_METRICS else (base - current)


def _check(checks: list[GateCheck], category: str, passed: bool, detail: str) -> None:
    checks.append(GateCheck(category=category, passed=passed, detail=detail))


def evaluate_gates(
    summary: Mapping[str, Any],
    baseline: Mapping[str, Any] | None,
    config: GateConfig,
) -> GateResult:
    """Evaluate all gate categories against *summary* and the reviewed *baseline*.

    Returns a :class:`GateResult` whose ``passed`` is ``True`` only when every
    check passes.  Failing closed means any missing/invalid prerequisite fails.
    """
    checks: list[GateCheck] = []

    if baseline is None:
        return GateResult(False, (GateCheck("baseline", False, "no baseline provided"),))

    if not summary.get("complete", False):
        _check(checks, "complete", False, "run is incomplete (smoke/limited)")

    infra = summary.get("infra_error_count", 0)
    mode = summary.get("mode")
    if mode == "live":
        # Any infrastructure error makes a live run invalid for quality comparison.
        if infra != 0:
            _check(checks, "infra_error", False, f"{infra} infra_error case(s) in live run")
    elif infra != baseline.get("infra_error_count", 0):
        # Deterministic replay: the infra_error count must match the baseline.
        _check(
            checks,
            "infra_error",
            False,
            f"infra_error count {infra} drifted from baseline {baseline.get('infra_error_count', 0)}",
        )

    if summary.get("dataset_hash") != baseline.get("dataset_hash"):
        _check(checks, "dataset_hash", False, "dataset hash mismatch with baseline")
    if summary.get("mode") != baseline.get("mode"):
        _check(checks, "mode", False, "run mode differs from baseline")
    if summary.get("config_signature") != baseline.get("config_signature"):
        _check(checks, "config_signature", False, "config signature mismatch with baseline")

    current = _unified_metrics(summary)
    base_metrics = baseline.get("metrics", {})

    for name, threshold in config.absolute_min.items():
        if threshold is None:
            continue
        value = current.get(name)
        if value is None:
            _check(checks, name, False, "required metric is null (zero denominator)")
        elif value < threshold - _EPS:
            _check(checks, name, False, f"{name}={value} below min {threshold}")
        else:
            _check(checks, name, True, f"{name}={value} >= min {threshold}")

    for name, threshold in config.absolute_max.items():
        if threshold is None:
            continue
        value = current.get(name)
        if value is None:
            _check(checks, name, False, "required metric is null (zero denominator)")
        elif value > threshold + _EPS:
            _check(checks, name, False, f"{name}={value} above max {threshold}")
        else:
            _check(checks, name, True, f"{name}={value} <= max {threshold}")

    for name, tolerance in config.relative_max_degradation.items():
        current_value = current.get(name)
        base_value = base_metrics.get(name)
        if current_value is None or base_value is None:
            _check(checks, f"relative:{name}", False, "metric missing for relative comparison")
            continue
        degradation = _degradation(name, base_value, current_value)
        if degradation > tolerance + _EPS:
            _check(
                checks,
                f"relative:{name}",
                False,
                f"degraded by {degradation} (tolerance {tolerance})",
            )
        else:
            _check(checks, f"relative:{name}", True, f"degradation {degradation} <= {tolerance}")

    return GateResult(passed=all(check.passed for check in checks), checks=tuple(checks))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lexeval-gate")
    parser.add_argument("--summary", required=True, help="path to summary.json")
    parser.add_argument("--baseline", default=None, help="path to the versioned baseline")
    parser.add_argument("--config", required=True, help="path to the versioned gate config")
    args = parser.parse_args(argv)

    config = load_gate_config(args.config)
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    baseline = load_baseline(args.baseline) if args.baseline else None
    result = evaluate_gates(summary, baseline, config)

    for check in result.checks:
        print(f"[{'PASS' if check.passed else 'FAIL'}] {check.category}: {check.detail}")
    print(f"gate {'PASSED' if result.passed else 'FAILED'}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
