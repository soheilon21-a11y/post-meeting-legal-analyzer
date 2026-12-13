"""Versioned baseline creation and loading (explicit, never automatic in CI).

A baseline stores the aggregate replay/live metrics plus the dataset hash and
config signature that identify the exact run it was produced from.  Baselines
are only written by an explicit local command with ``--force`` to overwrite.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

if TYPE_CHECKING:
    from collections.abc import Mapping


def _metrics_from_summary(summary: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(summary.get("overall", {}))
    if "structured_validity_rate" in summary:
        metrics["structured_validity_rate"] = summary["structured_validity_rate"]
    return metrics


def load_baseline(path: str | Path) -> dict[str, Any] | None:
    """Load a baseline file, or return ``None`` when it does not exist."""
    baseline_path = Path(path)
    if not baseline_path.exists():
        return None
    data = json.loads(baseline_path.read_text(encoding="utf-8"))
    if "metrics" not in data or "dataset_hash" not in data:
        raise ValueError(f"malformed baseline: {baseline_path}")
    return data


def save_baseline(
    summary: Mapping[str, Any],
    *,
    baseline_id: str,
    path: str | Path,
    force: bool = False,
) -> dict[str, Any]:
    """Write a baseline derived from a summary.  Refuses to overwrite unless
    ``force`` is set (baseline updates must be explicit and reviewed)."""
    baseline_path = Path(path)
    if baseline_path.exists() and not force:
        raise FileExistsError(f"baseline exists: {baseline_path} (use --force to overwrite)")
    baseline = {
        "baseline_id": baseline_id,
        "dataset_hash": summary.get("dataset_hash"),
        "mode": summary.get("mode"),
        "config_signature": summary.get("config_signature"),
        "infra_error_count": summary.get("infra_error_count", 0),
        "created": datetime.now(UTC).isoformat(),
        "metrics": _metrics_from_summary(summary),
    }
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(
        json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return baseline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lexeval-baseline")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="create a baseline from a summary")
    create.add_argument("--summary", required=True)
    create.add_argument("--baseline-id", required=True)
    create.add_argument("--output", required=True)
    create.add_argument("--force", action="store_true", help="overwrite an existing baseline")
    args = parser.parse_args(argv)

    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    baseline = save_baseline(
        summary,
        baseline_id=args.baseline_id,
        path=args.output,
        force=args.force,
    )
    print(f"wrote baseline {baseline['baseline_id']} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
