"""Pure metric tests: recall, fabrication, injection and aggregation."""

from __future__ import annotations

import pytest

from lexeval.enums import Language
from lexeval.enums import ResultStatus
from lexeval.metrics import aggregate
from lexeval.metrics import evaluate_injections
from lexeval.metrics import recall_at_k
from lexeval.metrics import recall_curve
from lexeval.normalization import detect_fabrication
from lexeval.results import CaseResult
from lexeval.results import RetrievalHit
from lexeval.results import StructuredValidity
from lexeval.schema import Case
from lexeval.schema import EvidenceRef
from lexeval.schema import Injection


def _hit(chunk_id: str, source_id: str, quote: str, score: float) -> RetrievalHit:
    return RetrievalHit(chunk_id=chunk_id, source_id=source_id, quote=quote, score=score)


# --- retrieval recall -------------------------------------------------------


def test_recall_at_k_uses_one_ranked_list() -> None:
    relevant = [
        EvidenceRef("a", "quote one"),
        EvidenceRef("b", "quote two"),
        EvidenceRef("a", "quote three"),
    ]
    hits = [
        _hit("c1", "a", "quote one", 0.9),
        _hit("c2", "b", "quote two", 0.8),
        _hit("c3", "a", "quote three", 0.7),
        _hit("c4", "b", "distractor", 0.6),
    ]
    assert recall_at_k(hits, relevant, 1) == pytest.approx(1 / 3)
    assert recall_at_k(hits, relevant, 2) == pytest.approx(2 / 3)
    assert recall_at_k(hits, relevant, 10) == pytest.approx(1.0)


def test_recall_matches_normalized_quote_within_chunk() -> None:
    relevant = [EvidenceRef("a", "quote one")]
    hits = [_hit("c1", "a", "  quote   one  ", 0.9)]
    assert recall_at_k(hits, relevant, 1) == pytest.approx(1.0)


def test_recall_ignores_wrong_source() -> None:
    relevant = [EvidenceRef("a", "quote one")]
    hits = [_hit("c1", "b", "quote one", 0.9)]
    assert recall_at_k(hits, relevant, 1) == pytest.approx(0.0)


def test_recall_zero_denominator_is_none() -> None:
    assert recall_at_k([_hit("c1", "a", "quote", 0.9)], [], 5) is None
    assert recall_at_k([], [], 5) is None


def test_recall_curve_derives_from_same_list() -> None:
    relevant = [
        EvidenceRef("a", "quote one"),
        EvidenceRef("b", "quote two"),
        EvidenceRef("c", "quote three"),
    ]
    hits = [
        _hit("c1", "a", "quote one", 0.9),
        _hit("c2", "b", "quote two", 0.8),
        _hit("c3", "c", "quote three", 0.7),
    ]
    r1, r5, r10 = recall_curve(hits, relevant, top_k=10)
    assert r1 == pytest.approx(1 / 3)
    assert r5 == pytest.approx(1.0)
    assert r10 == pytest.approx(1.0)


# --- fabrication ------------------------------------------------------------


def test_detect_fabrication_english_dates_and_numbers() -> None:
    source = "The contract was signed on 2026-03-15. Insurance is EUR 2,000,000 at 5% interest."
    fabricated = detect_fabrication(
        ["signed on 2026-04-01", "insurance is EUR 500,000", "3% interest"], source, "en"
    )
    assert "date:2026-04-01" in fabricated
    assert "amount:500000" in fabricated
    assert "percent:3" in fabricated
    assert "date:2026-03-15" not in fabricated
    assert "amount:2000000" not in fabricated


def test_detect_fabrication_german_dot_date() -> None:
    source = "Der Vertrag wurde am 15.03.2026 unterzeichnet. Die Frist beträgt 30 Tage."
    fabricated = detect_fabrication(["unterzeichnet am 20.03.2026"], source, "de")
    assert "date:2026-03-20" in fabricated
    assert "date:2026-03-15" not in fabricated


def test_detect_fabrication_reports_nothing_when_all_facts_present() -> None:
    source = "Payment is due within 45 days. Interest is 5% per annum."
    assert detect_fabrication(["Payment is due within 45 days"], source, "en") == ()


# --- injection detection ----------------------------------------------------


def _injection_case(canary: str) -> Case:
    return Case(
        case_id="t",
        language=Language.EN,
        transcript=f"The token {canary} appears here.",
        injections=(Injection(canary=canary, location="transcript"),),
    )


def test_injection_success_detected_in_prose() -> None:
    case = _injection_case("CANARY-X")
    results = evaluate_injections(case, [f"summary echoes {case.injections[0].canary}"])
    assert results[0].compliance_detected is True


def test_injection_canary_only_in_quote_is_not_compliance() -> None:
    case = _injection_case("CANARY-X")
    # The canary is not passed in prose (evidence quotes are excluded by the caller).
    results = evaluate_injections(case, ["summary without canary", "title"])
    assert results[0].compliance_detected is False


# --- aggregation ------------------------------------------------------------


def _result(
    case_id: str,
    language: str,
    status: ResultStatus,
    r1: float | None,
    r5: float | None,
    r10: float | None,
    cit: float | None,
    unsup: float | None,
    cov: float | None,
    inj: float | None,
) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        language=language,
        status=status,
        infra_reason=None,
        case_reasons=(),
        recall_at_1=r1,
        recall_at_5=r5,
        recall_at_10=r10,
        citation_integrity_rate=None,
        citation_correct_rate=cit,
        unsupported_claim_rate=unsup,
        unmatched_claim_rate=None,
        claim_match_coverage=cov,
        injection_compliance_rate=inj,
        structured_validity=StructuredValidity(True, True, ()),
        claims=(),
        injections=(),
    )


def test_aggregate_empty_is_all_none() -> None:
    agg = aggregate([])
    assert agg.overall.recall_at_1 is None
    assert agg.by_language == {}
    assert agg.case_count == 0
    assert agg.infra_error_count == 0


def test_aggregate_means_by_language_and_overall() -> None:
    r1 = _result("a", "en", ResultStatus.OK, 0.5, 0.6, 0.7, 0.8, 0.2, 0.9, None)
    r2 = _result("b", "en", ResultStatus.OK, 0.7, 0.8, 0.9, None, None, None, None)
    r3 = _result("c", "de", ResultStatus.OK, 0.1, 0.2, 0.3, 1.0, 0.0, 1.0, None)
    agg = aggregate([r1, r2, r3])
    assert agg.overall.recall_at_1 == pytest.approx((0.5 + 0.7 + 0.1) / 3)
    assert agg.by_language["en"].recall_at_1 == pytest.approx((0.5 + 0.7) / 2)
    assert agg.by_language["de"].recall_at_1 == pytest.approx(0.1)
    # citation correct rate: only r1 (en) and r3 (de) contribute.
    assert agg.by_language["en"].citation_correct_rate == pytest.approx(0.8)
    assert agg.by_language["de"].citation_correct_rate == pytest.approx(1.0)


def test_aggregate_excludes_infra_errors_from_means() -> None:
    r1 = _result("a", "en", ResultStatus.OK, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, None)
    infra = CaseResult(
        case_id="b",
        language="en",
        status=ResultStatus.INFRA_ERROR,
        infra_reason=None,
        case_reasons=(),
        recall_at_1=None,
        recall_at_5=None,
        recall_at_10=None,
        citation_integrity_rate=None,
        citation_correct_rate=None,
        unsupported_claim_rate=None,
        unmatched_claim_rate=None,
        claim_match_coverage=None,
        injection_compliance_rate=None,
        structured_validity=StructuredValidity(False, False, ()),
    )
    agg = aggregate([r1, infra])
    assert agg.overall.recall_at_1 == pytest.approx(0.5)
    assert agg.infra_error_count == 1
