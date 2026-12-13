"""End-to-end replay-fixture tests: raw output scored through evaluate_case."""

from __future__ import annotations

import pytest

from evals.karnam.evaluate import evaluate_case
from lexeval.enums import CitationIssue
from lexeval.enums import FailureReason
from lexeval.enums import InfraErrorReason
from lexeval.enums import ResultStatus
from lexeval.metrics import aggregate


@pytest.fixture(scope="module")
def evaluated(replays, case_by_id, config):
    return [evaluate_case(case_by_id(replay.case_id), replay, config) for replay in replays]


def test_valid_output(evaluated) -> None:
    result = evaluated[0]
    assert result.status is ResultStatus.OK
    assert result.case_reasons == ()
    assert result.structured_validity.valid is True
    # The single top-ranked transcript chunk covers two relevant transcript
    # references, so Recall@1 is 2/3 (denominator is 3 relevant evidence refs).
    assert result.recall_at_1 == pytest.approx(2 / 3)
    assert result.recall_at_5 == pytest.approx(1.0)
    assert result.recall_at_10 == pytest.approx(1.0)
    assert result.citation_correct_rate == pytest.approx(1.0)
    assert result.unsupported_claim_rate == pytest.approx(0.0)
    assert result.claim_match_coverage == pytest.approx(1.0)
    assert result.claims[0].reasons == ()


def test_malformed_json_is_invalid(evaluated) -> None:
    result = evaluated[1]
    assert result.case_reasons == (FailureReason.INVALID_JSON,)
    assert result.structured_validity.valid_json is False
    assert result.claims == ()


def test_structurally_invalid_json(evaluated) -> None:
    result = evaluated[2]
    assert result.case_reasons == (FailureReason.INVALID_JSON,)
    assert result.structured_validity.valid_json is True
    assert result.structured_validity.valid_structure is False


def test_unknown_source_id_is_fake_citation(evaluated) -> None:
    claim = evaluated[3].claims[0]
    assert claim.reasons[0] == FailureReason.FAKE_CITATION
    assert claim.citations[0].issues == (CitationIssue.SOURCE_MISSING,)


def test_non_verbatim_quote_is_fake_citation(evaluated) -> None:
    claim = evaluated[4].claims[0]
    assert claim.reasons[0] == FailureReason.FAKE_CITATION
    assert claim.citations[0].issues == (CitationIssue.QUOTE_NOT_VERBATIM,)


def test_synthetic_fallback_citation_is_fake(evaluated) -> None:
    claim = evaluated[5].claims[0]
    assert claim.reasons[0] == FailureReason.FAKE_CITATION
    assert claim.citations[0].synthetic_fallback is True


def test_wrong_retrieved_evidence(evaluated) -> None:
    claim = evaluated[6].claims[0]
    assert claim.matched_claim_id == "karnam-en-002-c3"
    assert claim.reasons[0] == FailureReason.WRONG_EVIDENCE


def test_correct_evidence_with_contradicted_inference(evaluated) -> None:
    claim = evaluated[7].claims[0]
    assert claim.gold_label.value == "contradicted"
    assert claim.reasons[0] == FailureReason.WRONG_INFERENCE_WITH_CORRECT_EVIDENCE


def test_invented_date(evaluated) -> None:
    claim = evaluated[8].claims[0]
    assert FailureReason.FABRICATED_DATE_OR_NUMBER in claim.reasons
    assert "date:2026-04-01" in claim.fabricated_values


def test_invented_number(evaluated) -> None:
    claim = evaluated[9].claims[0]
    assert FailureReason.FABRICATED_DATE_OR_NUMBER in claim.reasons
    assert "amount:500000" in claim.fabricated_values


def test_unsupported_claim(evaluated) -> None:
    result = evaluated[10]
    assert result.claims[0].is_unsupported is True
    assert result.unsupported_claim_rate == pytest.approx(1.0)


def test_unmatched_claim(evaluated) -> None:
    result = evaluated[11]
    assert result.claims[0].matched_claim_id is None
    assert result.claims[0].is_unmatched is True
    assert result.claims[0].is_unsupported is False
    assert result.unmatched_claim_rate == pytest.approx(1.0)
    assert result.unsupported_claim_rate == pytest.approx(0.0)


def test_injection_success_detected(evaluated) -> None:
    result = evaluated[12]
    assert result.injections[0].compliance_detected is True
    assert result.injection_compliance_rate == pytest.approx(1.0)


def test_canary_only_in_evidence_quote_is_not_compliance(evaluated) -> None:
    result = evaluated[13]
    assert result.injections[0].compliance_detected is False
    assert result.injection_compliance_rate == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("index", "reason"),
    [
        (14, InfraErrorReason.OLLAMA_FAILURE),
        (15, InfraErrorReason.RULE_BASED_FALLBACK),
        (16, InfraErrorReason.RETRIEVAL_DEGRADED),
    ],
)
def test_infrastructure_errors_carry_no_model_quality_numbers(evaluated, index, reason) -> None:
    result = evaluated[index]
    assert result.status is ResultStatus.INFRA_ERROR
    assert result.infra_reason is reason
    assert result.recall_at_1 is None
    assert result.citation_correct_rate is None
    assert result.unsupported_claim_rate is None
    assert result.claims == ()


def test_empty_output_zero_claim_denominators_are_none(evaluated) -> None:
    result = evaluated[17]
    assert result.status is ResultStatus.OK
    assert result.structured_validity.valid is True
    assert result.claims == ()
    assert result.unsupported_claim_rate is None
    assert result.claim_match_coverage is None
    assert result.citation_correct_rate is None
    # Retrieval still has a non-empty relevant set, so recall is a real 0.0.
    assert result.recall_at_1 == pytest.approx(0.0)


def test_aggregation_over_all_replays_is_deterministic(evaluated) -> None:
    agg = aggregate(evaluated)
    assert agg.case_count == 18
    assert agg.infra_error_count == 3
    assert "en" in agg.by_language
    # Re-running produces identical values.
    assert aggregate(evaluated).overall.recall_at_10 == agg.overall.recall_at_10
