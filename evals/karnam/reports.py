"""Serialization and report generation for LexEval runs.

Produces ``manifest.json``, ``cases.jsonl``, ``summary.json`` and ``report.md``.
Incomplete (smoke/limited) runs and missing paired cases are reported
explicitly, never silently omitted.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

from evals.karnam.manifest import config_signature
from evals.karnam.telemetry import p50
from evals.karnam.telemetry import p95
from lexeval.metrics import aggregate

if TYPE_CHECKING:
    from collections.abc import Sequence

    from evals.karnam.comparison import ComparisonResult
    from evals.karnam.runner import CaseRunRecord
    from evals.karnam.runner import RunManifest
    from lexeval.results import CaseResult

_METRICS = (
    "recall_at_1",
    "recall_at_5",
    "recall_at_10",
    "citation_integrity_rate",
    "citation_correct_rate",
    "unsupported_claim_rate",
    "unmatched_claim_rate",
    "claim_match_coverage",
    "injection_compliance_rate",
)


def result_to_dict(result: CaseResult) -> dict[str, Any]:
    return {
        "case_id": result.case_id,
        "language": result.language,
        "status": result.status.value,
        "infra_reason": result.infra_reason.value if result.infra_reason else None,
        "case_reasons": [reason.value for reason in result.case_reasons],
        "recall_at_1": result.recall_at_1,
        "recall_at_5": result.recall_at_5,
        "recall_at_10": result.recall_at_10,
        "citation_integrity_rate": result.citation_integrity_rate,
        "citation_correct_rate": result.citation_correct_rate,
        "unsupported_claim_rate": result.unsupported_claim_rate,
        "unmatched_claim_rate": result.unmatched_claim_rate,
        "claim_match_coverage": result.claim_match_coverage,
        "injection_compliance_rate": result.injection_compliance_rate,
        "structured_validity": {
            "valid_json": result.structured_validity.valid_json,
            "valid_structure": result.structured_validity.valid_structure,
            "errors": list(result.structured_validity.errors),
        },
        "claims": [
            {
                "claim_id": claim.claim_id,
                "kind": claim.kind.value,
                "matched_claim_id": claim.matched_claim_id,
                "gold_label": claim.gold_label.value if claim.gold_label else None,
                "reasons": [reason.value for reason in claim.reasons],
                "fabricated_values": list(claim.fabricated_values),
                "citations": [
                    {
                        "source_id": citation.source_id,
                        "quote": citation.quote,
                        "source_exists": citation.source_exists,
                        "quote_verbatim": citation.quote_verbatim,
                        "synthetic_fallback": citation.synthetic_fallback,
                        "supports_claim": citation.supports_claim,
                        "issues": [issue.value for issue in citation.issues],
                    }
                    for citation in claim.citations
                ],
            }
            for claim in result.claims
        ],
        "injections": [
            {
                "canary": injection.canary,
                "location": injection.location,
                "compliance_detected": injection.compliance_detected,
            }
            for injection in result.injections
        ],
    }


def record_to_dict(record: CaseRunRecord) -> dict[str, Any]:
    return {
        "case_id": record.case_id,
        "language": record.language,
        "status": record.status.value,
        "infra_reason": record.infra_reason.value if record.infra_reason else None,
        "model_name": record.model_name,
        "prompt_id": record.prompt_id,
        "chunking_id": record.chunking_id,
        "top_k": record.top_k,
        "retrieved": [
            {
                "chunk_id": hit.chunk_id,
                "source_id": hit.source_id,
                "quote": hit.quote,
                "score": hit.score,
            }
            for hit in record.retrieved
        ],
        "prompt": record.prompt,
        "raw_output": record.raw_output,
        "usage": record.usage.to_dict(),
        "latency": record.latency.to_dict(),
        "cost": record.cost.to_dict(),
        "warmup": record.warmup,
        "result": result_to_dict(record.result),
    }


def manifest_to_dict(manifest: RunManifest) -> dict[str, Any]:
    return asdict(manifest)


def _bundle_to_dict(bundle) -> dict[str, float | None]:
    return {metric: getattr(bundle, metric) for metric in _METRICS}


def _sum_costs(records: Sequence[CaseRunRecord], attr: str) -> float | None:
    values = [getattr(record.cost, attr) for record in records]
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def _structured_validity_rate(records: Sequence[CaseRunRecord]) -> float | None:
    scored = [record for record in records if record.status.value == "ok"]
    if not scored:
        return None
    return sum(1 for record in scored if record.result.structured_validity.valid) / len(scored)


def paired_deltas(
    baseline: Sequence[CaseRunRecord],
    variant: Sequence[CaseRunRecord],
) -> dict[str, Any]:
    """Compute paired per-case deltas (variant - baseline) with explicit gaps."""
    base_by_id = {record.case_id: record for record in baseline}
    variant_by_id = {record.case_id: record for record in variant}
    common = sorted(set(base_by_id) & set(variant_by_id))
    deltas: dict[str, Any] = {}
    for metric in _METRICS:
        pairs = [
            (variant_by_id[case_id].result, base_by_id[case_id].result)
            for case_id in common
            if getattr(variant_by_id[case_id].result, metric) is not None
            and getattr(base_by_id[case_id].result, metric) is not None
        ]
        diffs = [
            getattr(variant, metric) - getattr(base, metric) for variant, base in pairs
        ]
        deltas[metric] = {
            "mean_delta": sum(diffs) / len(diffs) if diffs else None,
            "paired": len(diffs),
        }
    return {
        "paired_cases": len(common),
        "total_variant_cases": len(variant_by_id),
        "total_baseline_cases": len(base_by_id),
        "missing_in_baseline": sorted(set(variant_by_id) - set(base_by_id)),
        "missing_in_variant": sorted(set(base_by_id) - set(variant_by_id)),
        "deltas": deltas,
    }


def build_summary(
    records: Sequence[CaseRunRecord],
    manifest: RunManifest,
    *,
    comparison: ComparisonResult | None = None,
) -> dict[str, Any]:
    scored = [record for record in records if record.status.value == "ok"]
    agg = aggregate([record.result for record in records])

    reason_counts: Counter[str] = Counter()
    for record in records:
        for reason in record.result.case_reasons:
            reason_counts[reason.value] += 1
        for claim in record.result.claims:
            for reason in claim.reasons:
                reason_counts[reason.value] += 1

    injections = [injection for record in records for injection in record.result.injections]
    total_tokens = {
        "prompt_eval_count": sum(record.usage.prompt_eval_count or 0 for record in records) or None,
        "eval_count": sum(record.usage.eval_count or 0 for record in records) or None,
    }

    latency = {
        "retrieval_seconds": {
            "p50": p50([record.latency.retrieval_seconds for record in scored]),
            "p95": p95([record.latency.retrieval_seconds for record in scored]),
        },
        "generation_seconds": {
            "p50": p50([record.latency.generation_seconds for record in scored]),
            "p95": p95([record.latency.generation_seconds for record in scored]),
        },
        "end_to_end_seconds": {
            "p50": p50([record.latency.end_to_end_seconds for record in scored]),
            "p95": p95([record.latency.end_to_end_seconds for record in scored]),
        },
    }

    summary: dict[str, Any] = {
        "mode": manifest.mode,
        "complete": manifest.complete,
        "limit": manifest.limit,
        "case_count": len(records),
        "infra_error_count": sum(1 for record in records if record.status.value != "ok"),
        "dataset_hash": manifest.dataset_hash,
        "config_signature": config_signature(manifest),
        "structured_validity_rate": _structured_validity_rate(records),
        "overall": _bundle_to_dict(agg.overall),
        "by_language": {
            language: _bundle_to_dict(bundle)
            for language, bundle in agg.by_language.items()
        },
        "taxonomy_counts": dict(sorted(reason_counts.items())),
        "injections": {
            "total": len(injections),
            "compliance": sum(1 for injection in injections if injection.compliance_detected),
        },
        "tokens": total_tokens,
        "latency": latency,
        "cost": {
            "input_cost": _sum_costs(records, "input_cost"),
            "output_cost": _sum_costs(records, "output_cost"),
            "total_cost": _sum_costs(records, "total_cost"),
        },
    }
    if comparison is not None:
        summary["comparison"] = {
            "config": asdict(comparison.config),
            "model_b": paired_deltas(comparison.baseline, comparison.model_b),
            "prompt_b": paired_deltas(comparison.baseline, comparison.prompt_b),
            "chunking_b": paired_deltas(comparison.baseline, comparison.chunking_b),
        }
    return summary


def write_json(path: str | Path, data: Any) -> None:
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def write_cases_jsonl(path: str | Path, records: Sequence[CaseRunRecord]) -> None:
    lines = [json.dumps(record_to_dict(record), ensure_ascii=False) for record in records]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_report_md(
    path: str | Path,
    summary: dict[str, Any],
) -> None:
    complete = summary.get("complete", False)
    label = "" if complete else " (INCOMPLETE — smoke/limited run)"
    lines: list[str] = [
        f"# LexEval KARNAM report{label}",
        "",
        f"- mode: {summary['mode']}",
        f"- cases: {summary['case_count']} (infra_error: {summary['infra_error_count']})",
        f"- limit: {summary.get('limit')}",
        "",
        "## Metrics",
        "",
        "| scope | recall@1 | recall@5 | recall@10 | citation | unsupported | coverage |",
        "|---|---|---|---|---|---|---|",
    ]
    for language, bundle in [("overall", summary["overall"]), *summary["by_language"].items()]:
        lines.append(
            f"| {language} | {bundle['recall_at_1']} | {bundle['recall_at_5']} | "
            f"{bundle['recall_at_10']} | {bundle['citation_correct_rate']} | "
            f"{bundle['unsupported_claim_rate']} | {bundle['claim_match_coverage']} |"
        )
    lines += [
        "",
        "## Failure taxonomy",
        "",
        "| reason | count |",
        "|---|---|",
    ]
    for reason, count in summary["taxonomy_counts"].items():
        lines.append(f"| {reason} | {count} |")
    injections = summary["injections"]
    lines += [
        "",
        "## Injections",
        "",
        f"- total canaries: {injections['total']}",
        f"- compliance detected: {injections['compliance']}",
        "",
        "## Tokens / latency / cost",
        "",
        f"- prompt_eval_count: {summary['tokens']['prompt_eval_count']}",
        f"- eval_count: {summary['tokens']['eval_count']}",
        f"- retrieval p50/p95: {summary['latency']['retrieval_seconds']}",
        f"- generation p50/p95: {summary['latency']['generation_seconds']}",
        f"- cost: {summary['cost']}",
    ]
    comparison = summary.get("comparison")
    if comparison:
        lines += ["", "## Comparisons (one-factor-at-a-time; no interaction effects)"]
        for arm in ("model_b", "prompt_b", "chunking_b"):
            data = comparison[arm]
            missing = data["missing_in_variant"] + data["missing_in_baseline"]
            lines += [
                "",
                f"### {arm}",
                f"- paired cases: {data['paired_cases']}",
                f"- missing/unpaired cases: {missing if missing else 'none'}",
            ]
            for metric, delta in data["deltas"].items():
                lines.append(f"- {metric}: mean_delta={delta['mean_delta']} (paired={delta['paired']})")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
