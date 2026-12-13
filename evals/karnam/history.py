"""Append-only run history and concise trend reports.

History stores *summaries only* (no raw prompts, transcripts or per-case
output).  Append is an explicit local command; PR CI never auto-commits history.
Duplicate run IDs are rejected deterministically; malformed lines are skipped
and counted; incomplete runs are recorded but flagged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

if TYPE_CHECKING:
    from collections.abc import Mapping
    from collections.abc import Sequence

_CORE_METRICS = (
    "recall_at_1",
    "recall_at_5",
    "recall_at_10",
    "citation_correct_rate",
    "unsupported_claim_rate",
    "claim_match_coverage",
    "injection_compliance_rate",
    "structured_validity_rate",
)


def new_run_id(timestamp: str | None = None) -> str:
    stamp = timestamp or datetime.now(UTC).isoformat()
    digest = hashlib.sha256(stamp.encode("utf-8")).hexdigest()[:10]
    return f"run-{digest}"


def build_history_entry(
    summary: Mapping[str, Any],
    manifest: Any,
    *,
    run_id: str | None = None,
    baseline_id: str | None = None,
    gate_passed: bool | None = None,
) -> dict[str, Any]:
    metrics = dict(summary.get("overall", {}))
    if "structured_validity_rate" in summary:
        metrics["structured_validity_rate"] = summary["structured_validity_rate"]
    return {
        "run_id": run_id or new_run_id(manifest.timestamp),
        "timestamp": manifest.timestamp,
        "git_sha": manifest.git_sha,
        "dataset_hash": manifest.dataset_hash,
        "config_signature": summary.get("config_signature"),
        "mode": manifest.mode,
        "complete": manifest.complete,
        "model_name": manifest.model_name,
        "prompt_id": manifest.prompt_id,
        "chunking_id": manifest.chunking_id,
        "metrics": metrics,
        "tokens": summary.get("tokens", {}),
        "latency": summary.get("latency", {}),
        "cost": summary.get("cost", {}),
        "gate_passed": gate_passed,
        "baseline_id": baseline_id,
    }


def _valid_entry(entry: Mapping[str, Any]) -> bool:
    return (
        isinstance(entry.get("run_id"), str)
        and bool(entry.get("run_id"))
        and isinstance(entry.get("mode"), str)
        and isinstance(entry.get("complete"), bool)
        and isinstance(entry.get("metrics"), dict)
    )


def load_history(path: str | Path) -> list[dict[str, Any]]:
    """Load history entries, skipping malformed lines and keeping the first
    occurrence of each run ID (deterministic deduplication)."""
    history_path = Path(path)
    if not history_path.exists():
        return []
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for _line_no, line in enumerate(history_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            entry = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not _valid_entry(entry):
            continue
        run_id = entry["run_id"]
        if run_id in seen:
            continue
        seen.add(run_id)
        entries.append(entry)
    return entries


def append_history(path: str | Path, entry: Mapping[str, Any]) -> tuple[bool, str]:
    """Append *entry* if its run ID is new.  Returns ``(appended, message)``."""
    if not _valid_entry(entry):
        return False, "invalid entry (requires run_id, mode, complete, metrics)"
    existing = {item["run_id"] for item in load_history(path)}
    run_id = entry["run_id"]
    if run_id in existing:
        return False, f"duplicate run_id {run_id}: not appended"
    history_path = Path(path)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return True, f"appended {run_id}"


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def render_trends(entries: Sequence[Mapping[str, Any]], last: int | None = None) -> str:
    """Render the most recent *last* runs as a concise Markdown table."""
    ordered = list(entries)
    if last is not None and last > 0:
        ordered = ordered[-last:]
    ordered = list(reversed(ordered))
    if not ordered:
        return "_No history recorded._"

    header = (
        "| run_id | date | mode | complete | recall@10 | citation | unsupported | "
        "coverage | injection | structured | eval tokens | gate |"
    )
    separator = "|---|---|---|---|---|---|---|---|---|---|---|---|"
    lines = [header, separator]
    for entry in ordered:
        metrics = entry.get("metrics", {})
        tokens = entry.get("tokens", {})
        gate = entry.get("gate_passed")
        gate_text = "-" if gate is None else ("pass" if gate else "fail")
        lines.append(
            f"| {entry['run_id']} | {entry.get('timestamp', '')[:10]} | {entry.get('mode')} | "
            f"{'yes' if entry.get('complete') else 'no'} | "
            f"{_fmt(metrics.get('recall_at_10'))} | {_fmt(metrics.get('citation_correct_rate'))} | "
            f"{_fmt(metrics.get('unsupported_claim_rate'))} | {_fmt(metrics.get('claim_match_coverage'))} | "
            f"{_fmt(metrics.get('injection_compliance_rate'))} | {_fmt(metrics.get('structured_validity_rate'))} | "
            f"{_fmt(tokens.get('eval_count'))} | {gate_text} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lexeval-history")
    sub = parser.add_subparsers(dest="command", required=True)

    append_parser = sub.add_parser("append", help="append a successful result")
    append_parser.add_argument("--summary", required=True)
    append_parser.add_argument("--manifest", required=True)
    append_parser.add_argument("--history", required=True)
    append_parser.add_argument("--run-id", default=None)
    append_parser.add_argument("--baseline-id", default=None)
    append_parser.add_argument("--gate-result", default=None, help="gate result JSON file")

    render_parser = sub.add_parser("render", help="render a trend table")
    render_parser.add_argument("--history", required=True)
    render_parser.add_argument("--last", type=int, default=None)

    args = parser.parse_args(argv)
    if args.command == "append":
        summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        gate_passed = None
        if args.gate_result:
            gate_passed = json.loads(Path(args.gate_result).read_text(encoding="utf-8")).get("passed")
        entry = build_history_entry(
            summary,
            manifest,
            run_id=args.run_id,
            baseline_id=args.baseline_id,
            gate_passed=gate_passed,
        )
        appended, message = append_history(args.history, entry)
        print(message)
        return 0 if appended else 1
    if args.command == "render":
        print(render_trends(load_history(args.history), last=args.last), end="")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
