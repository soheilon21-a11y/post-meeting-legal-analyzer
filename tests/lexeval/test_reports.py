"""Report generation tests: serialization, null cost, incompleteness, gaps."""

from __future__ import annotations

import dataclasses
import json

import pytest

from evals.karnam import reports
from evals.karnam.manifest import build_manifest
from evals.karnam.reports import paired_deltas
from evals.karnam.runner import CaseRunRecord
from evals.karnam.runner import RunConfig
from evals.karnam.telemetry import CostBreakdown
from evals.karnam.telemetry import Latency
from evals.karnam.telemetry import TokenUsage
from lexeval.enums import ResultStatus
from lexeval.results import CaseResult
from lexeval.results import StructuredValidity


@pytest.fixture(scope="module")
def replay_records(dataset, replays):
    from evals.karnam.config import load_config
    from evals.karnam.replay import run_replay

    return run_replay(dataset, replays, load_config())


def _record(case_id: str, *, recall_at_10: float | None = None) -> CaseRunRecord:
    result = CaseResult(
        case_id=case_id,
        language="en",
        status=ResultStatus.OK,
        infra_reason=None,
        case_reasons=(),
        recall_at_1=None,
        recall_at_5=None,
        recall_at_10=recall_at_10,
        citation_integrity_rate=None,
        citation_correct_rate=None,
        unsupported_claim_rate=None,
        unmatched_claim_rate=None,
        claim_match_coverage=None,
        injection_compliance_rate=None,
        structured_validity=StructuredValidity(True, True, ()),
        claims=(),
        injections=(),
    )
    return CaseRunRecord(
        case_id=case_id,
        language="en",
        status=ResultStatus.OK,
        infra_reason=None,
        model_name="",
        prompt_id="",
        chunking_id="",
        top_k=10,
        retrieved=(),
        prompt=None,
        raw_output=None,
        usage=TokenUsage(),
        latency=Latency(),
        cost=CostBreakdown(),
        warmup=False,
        result=result,
    )


def test_record_serialization_is_json(replay_records) -> None:
    for record in replay_records:
        json.dumps(reports.record_to_dict(record))


def test_summary_null_cost_without_pricing(replay_records, dataset) -> None:
    manifest = build_manifest(dataset=dataset, config=RunConfig(), mode="replay", limit=None, complete=True)
    summary = reports.build_summary(replay_records, manifest)
    assert summary["cost"]["total_cost"] is None
    assert summary["cost"]["input_cost"] is None
    assert summary["cost"]["output_cost"] is None


def test_summary_is_incomplete_when_limited(replay_records, dataset) -> None:
    manifest = build_manifest(dataset=dataset, config=RunConfig(), mode="replay", limit=12, complete=False)
    summary = reports.build_summary(replay_records, manifest)
    assert summary["complete"] is False
    assert summary["limit"] == 12


def test_missing_paired_cases_are_explicit() -> None:
    baseline = [_record("a", recall_at_10=0.5), _record("b", recall_at_10=0.6)]
    variant = [_record("b", recall_at_10=0.7), _record("c", recall_at_10=0.8)]
    deltas = paired_deltas(baseline, variant)
    assert deltas["missing_in_baseline"] == ["c"]
    assert deltas["missing_in_variant"] == ["a"]
    assert deltas["paired_cases"] == 1
    assert deltas["deltas"]["recall_at_10"]["mean_delta"] == pytest.approx(0.1)


def test_summary_token_and_latency_fields(replay_records, dataset) -> None:
    record = dataclasses.replace(
        replay_records[0],
        usage=TokenUsage(prompt_eval_count=100, eval_count=50),
        latency=Latency(retrieval_seconds=0.1, generation_seconds=0.2, end_to_end_seconds=0.3),
    )
    manifest = build_manifest(dataset=dataset, config=RunConfig(), mode="replay", limit=None, complete=True)
    summary = reports.build_summary([record], manifest)
    assert summary["tokens"]["prompt_eval_count"] == 100
    assert summary["tokens"]["eval_count"] == 50
    assert summary["latency"]["generation_seconds"]["p50"] == pytest.approx(0.2)


def test_report_files_are_written(replay_records, dataset, tmp_path) -> None:
    manifest = build_manifest(dataset=dataset, config=RunConfig(), mode="replay", limit=None, complete=True)
    reports.write_cases_jsonl(tmp_path / "cases.jsonl", replay_records)
    reports.write_json(tmp_path / "manifest.json", reports.manifest_to_dict(manifest))
    summary = reports.build_summary(replay_records, manifest)
    reports.write_json(tmp_path / "summary.json", summary)
    reports.write_report_md(tmp_path / "report.md", summary)

    assert (tmp_path / "cases.jsonl").exists()
    assert (tmp_path / "manifest.json").exists()
    assert (tmp_path / "summary.json").exists()
    assert (tmp_path / "report.md").exists()
    parsed = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert "overall" in parsed
    assert "by_language" in parsed
    assert "INCOMPLETE" not in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_incomplete_report_md_is_labelled(replay_records, dataset, tmp_path) -> None:
    manifest = build_manifest(dataset=dataset, config=RunConfig(), mode="replay", limit=12, complete=False)
    summary = reports.build_summary(replay_records, manifest)
    reports.write_report_md(tmp_path / "report.md", summary)
    assert "INCOMPLETE" in (tmp_path / "report.md").read_text(encoding="utf-8")
