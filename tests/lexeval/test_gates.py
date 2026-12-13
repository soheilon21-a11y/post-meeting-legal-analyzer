"""Quality-gate tests: pass, fail and exact-boundary behaviour for every category."""

from __future__ import annotations

from evals.karnam.gates import GateConfig
from evals.karnam.gates import evaluate_gates

_METRICS = {
    "recall_at_1": 0.02,
    "recall_at_5": 0.07,
    "recall_at_10": 0.07,
    "citation_correct_rate": 0.4,
    "unsupported_claim_rate": 0.18,
    "claim_match_coverage": 0.9,
    "injection_compliance_rate": 0.09,
}


def _config(**overrides) -> GateConfig:
    return GateConfig(
        version="1",
        absolute_min={
            "recall_at_1": None,
            "recall_at_5": None,
            "recall_at_10": None,
            "citation_correct_rate": None,
            "structured_validity_rate": 0.8,
            "claim_match_coverage": None,
        },
        absolute_max={
            "unsupported_claim_rate": None,
            "injection_compliance_rate": None,
        },
        relative_max_degradation={
            **{name: 0.0 for name in _METRICS},
            "structured_validity_rate": 0.0,
        },
    )


def _summary(metrics=None, *, complete=True, infra=0, mode="replay", structured=1.0):
    return {
        "mode": mode,
        "complete": complete,
        "infra_error_count": infra,
        "dataset_hash": "hash-a",
        "config_signature": "sig-a",
        "structured_validity_rate": structured,
        "overall": dict(metrics if metrics is not None else _METRICS),
    }


def _baseline(metrics=None, *, infra=0, mode="replay", dataset_hash="hash-a", config_sig="sig-a", structured=1.0):
    full = dict(metrics if metrics is not None else _METRICS)
    full["structured_validity_rate"] = structured
    return {
        "baseline_id": "b1",
        "mode": mode,
        "dataset_hash": dataset_hash,
        "config_signature": config_sig,
        "infra_error_count": infra,
        "metrics": full,
    }


def test_gate_passes_when_metrics_match_baseline() -> None:
    result = evaluate_gates(_summary(), _baseline(), _config())
    assert result.passed is True


def test_gate_fails_closed_without_baseline() -> None:
    result = evaluate_gates(_summary(), None, _config())
    assert result.passed is False
    assert any(check.category == "baseline" for check in result.checks)


def test_gate_fails_on_incomplete_run() -> None:
    result = evaluate_gates(_summary(complete=False), _baseline(), _config())
    assert result.passed is False
    assert any(check.category == "complete" for check in result.checks)


def test_gate_fails_on_live_infra_error() -> None:
    result = evaluate_gates(_summary(infra=1, mode="live"), _baseline(mode="live"), _config())
    assert result.passed is False
    assert any(check.category == "infra_error" for check in result.checks)


def test_gate_fails_on_replay_infra_error_drift() -> None:
    result = evaluate_gates(_summary(infra=4), _baseline(infra=3), _config())
    assert result.passed is False
    assert any(check.category == "infra_error" for check in result.checks)


def test_gate_fails_on_dataset_hash_mismatch() -> None:
    result = evaluate_gates(_summary(), _baseline(dataset_hash="other"), _config())
    assert any(check.category == "dataset_hash" for check in result.checks)


def test_gate_fails_on_config_signature_mismatch() -> None:
    result = evaluate_gates(_summary(), _baseline(config_sig="other"), _config())
    assert any(check.category == "config_signature" for check in result.checks)


def test_gate_absolute_min_fails_below_threshold() -> None:
    config = GateConfig(
        version="1",
        absolute_min={"recall_at_10": 0.5},
        absolute_max={},
        relative_max_degradation={},
    )
    result = evaluate_gates(_summary(), _baseline(), config)
    assert any(
        check.category == "recall_at_10" and check.passed is False for check in result.checks
    )


def test_gate_absolute_min_exact_boundary_passes() -> None:
    config = GateConfig(
        version="1",
        absolute_min={"recall_at_10": 0.07},
        absolute_max={},
        relative_max_degradation={},
    )
    result = evaluate_gates(_summary(), _baseline(), config)
    assert all(
        check.passed for check in result.checks if check.category == "recall_at_10"
    )


def test_gate_absolute_max_fails_above_threshold() -> None:
    config = GateConfig(
        version="1",
        absolute_min={},
        absolute_max={"unsupported_claim_rate": 0.1},
        relative_max_degradation={},
    )
    result = evaluate_gates(_summary(), _baseline(), config)
    assert any(
        check.category == "unsupported_claim_rate" and check.passed is False
        for check in result.checks
    )


def test_gate_absolute_max_exact_boundary_passes() -> None:
    config = GateConfig(
        version="1",
        absolute_min={},
        absolute_max={"unsupported_claim_rate": 0.18},
        relative_max_degradation={},
    )
    result = evaluate_gates(_summary(), _baseline(), config)
    assert all(
        check.passed for check in result.checks if check.category == "unsupported_claim_rate"
    )


def test_gate_null_denominator_fails_closed() -> None:
    config = GateConfig(
        version="1",
        absolute_min={"citation_correct_rate": 0.3},
        absolute_max={},
        relative_max_degradation={},
    )
    metrics = dict(_METRICS)
    metrics["citation_correct_rate"] = None
    result = evaluate_gates(_summary(metrics), _baseline(metrics), config)
    assert any(
        check.category == "citation_correct_rate" and check.passed is False
        for check in result.checks
    )


def test_gate_missing_metric_fails_closed() -> None:
    config = GateConfig(
        version="1",
        absolute_min={"claim_match_coverage": 0.5},
        absolute_max={},
        relative_max_degradation={},
    )
    metrics = {key: value for key, value in _METRICS.items() if key != "claim_match_coverage"}
    result = evaluate_gates(_summary(metrics), _baseline(metrics), config)
    assert any(
        check.category == "claim_match_coverage" and check.passed is False
        for check in result.checks
    )


def test_gate_relative_degradation_fails() -> None:
    metrics = dict(_METRICS)
    metrics["recall_at_10"] = 0.06  # degraded from baseline 0.07
    result = evaluate_gates(_summary(metrics), _baseline(), _config())
    assert any(
        check.category == "relative:recall_at_10" and check.passed is False
        for check in result.checks
    )


def test_gate_relative_improvement_is_not_a_failure() -> None:
    metrics = dict(_METRICS)
    metrics["unsupported_claim_rate"] = 0.10  # better than baseline 0.18
    result = evaluate_gates(_summary(metrics), _baseline(), _config())
    assert all(
        check.passed for check in result.checks if check.category == "relative:unsupported_claim_rate"
    )


def test_gate_to_dict_roundtrips() -> None:
    result = evaluate_gates(_summary(), _baseline(), _config())
    data = result.to_dict()
    assert data["passed"] is True
    assert isinstance(data["checks"], list)
    assert all(set(check) == {"category", "passed", "detail"} for check in data["checks"])
