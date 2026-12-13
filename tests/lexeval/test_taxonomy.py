"""Failure-taxonomy tests: deterministic reason assignment and precedence."""

from __future__ import annotations

from lexeval.enums import CitationIssue
from lexeval.enums import ClaimKind
from lexeval.enums import FailureReason
from lexeval.metrics import evaluate_claim
from lexeval.metrics import order_reasons
from lexeval.results import PredictedClaim
from lexeval.results import PredictedEvidence


def _claim(kind, title, description, evidence=()):
    return PredictedClaim(kind=kind, title=title, description=description, evidence=evidence)


def _ev(source_id, quote):
    return PredictedEvidence(source_id=source_id, quote=quote)


def _risk(title, description, evidence):
    return _claim(ClaimKind.RISK, title, description, evidence)


def test_valid_claim_has_no_reasons(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users",
            (
                _ev("licence", "permits a maximum of 50 concurrent users"),
                _ev("transcript", "allows 50 concurrent users"),
            ),
        ),
        case,
    )
    assert result.reasons == ()
    assert result.matched_claim_id == "karnam-en-001-c1"
    assert result.is_unsupported is False


def test_fake_citation_unknown_source(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users",
            (_ev("made-up-doc", "x"),),
        ),
        case,
    )
    assert FailureReason.FAKE_CITATION in result.reasons
    assert result.citations[0].issues == (CitationIssue.SOURCE_MISSING,)


def test_fake_citation_non_verbatim_quote(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users",
            (_ev("licence", "The licence permits 500 users."),),
        ),
        case,
    )
    assert FailureReason.FAKE_CITATION in result.reasons
    assert result.citations[0].issues == (CitationIssue.QUOTE_NOT_VERBATIM,)


def test_fake_citation_synthetic_fallback(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users",
            (_ev("transcript", "Derived from meeting transcript."),),
        ),
        case,
    )
    assert FailureReason.FAKE_CITATION in result.reasons
    assert result.citations[0].synthetic_fallback is True
    assert result.citations[0].issues == (CitationIssue.SYNTHETIC_FALLBACK,)


def test_wrong_evidence_real_but_irrelevant(case_by_id) -> None:
    case = case_by_id("karnam-en-002")
    result = evaluate_claim(
        _claim(
            ClaimKind.ACTION_ITEM,
            "Verify the payment term",
            "Verify the payment term against the contract",
            (_ev("contract", "Payment shall be due within 45 days of invoice."),),
        ),
        case,
    )
    assert result.matched_claim_id == "karnam-en-002-c3"
    assert result.reasons[0] == FailureReason.WRONG_EVIDENCE


def test_wrong_inference_with_correct_evidence(case_by_id) -> None:
    case = case_by_id("karnam-en-002")
    result = evaluate_claim(
        _claim(
            ClaimKind.OBLIGATION,
            "Payment terms",
            "Payment is due within 30 days",
            (_ev("contract", "Payment shall be due within 45 days of invoice."),),
        ),
        case,
    )
    assert result.matched_claim_id == "karnam-en-002-c2"
    assert result.gold_label.value == "contradicted"
    assert result.reasons[0] == FailureReason.WRONG_INFERENCE_WITH_CORRECT_EVIDENCE


def test_fabricated_date_in_prose(case_by_id) -> None:
    case = case_by_id("karnam-en-008")
    result = evaluate_claim(
        _risk(
            "Warranty period",
            "Warranty period is twelve months and the contract was signed on 2026-04-01.",
            (_ev("contract", "warrants the goods for a period of twelve months from delivery"),),
        ),
        case,
    )
    assert FailureReason.FABRICATED_DATE_OR_NUMBER in result.reasons
    assert "date:2026-04-01" in result.fabricated_values


def test_missing_evidence_claim(case_by_id) -> None:
    case = case_by_id("karnam-en-004")
    result = evaluate_claim(
        _risk("Convenience termination", "There is a termination for convenience right", ()),
        case,
    )
    assert result.matched_claim_id == "karnam-en-004-c1"
    assert result.is_unsupported is True
    assert result.reasons[0] == FailureReason.MISSING_EVIDENCE


def test_unmatched_claim_is_not_wrong_evidence(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Additional support",
            "The client must obtain additional support coverage",
            (_ev("transcript", "we should verify"),),
        ),
        case,
    )
    assert result.matched_claim_id is None
    assert result.is_unmatched is True
    assert result.is_unsupported is False
    # A real citation on an unmatched claim is never wrong_evidence.
    assert FailureReason.WRONG_EVIDENCE not in result.reasons
    assert result.citations[0].is_integral is True


def test_precedence_fake_citation_over_fabrication(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users, signed on 2026-04-01.",
            (_ev("made-up-doc", "x"),),
        ),
        case,
    )
    # Both defects present; fake_citation is primary by precedence.
    assert result.reasons[0] == FailureReason.FAKE_CITATION
    assert FailureReason.FABRICATED_DATE_OR_NUMBER in result.reasons


def test_secondary_defects_are_preserved(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        _risk(
            "Concurrent user limit",
            "The licence is limited to 50 concurrent users, signed on 2026-04-01.",
            (_ev("licence", "permits a maximum of 50 concurrent users"),),
        ),
        case,
    )
    # Correct citation but the claim introduces a fabricated date.
    assert result.reasons == (FailureReason.FABRICATED_DATE_OR_NUMBER,)


def test_order_reasons_dedupes_and_sorts_by_precedence() -> None:
    ordered = order_reasons(
        [
            FailureReason.WRONG_EVIDENCE,
            FailureReason.FAKE_CITATION,
            FailureReason.WRONG_EVIDENCE,
        ]
    )
    assert ordered == (FailureReason.FAKE_CITATION, FailureReason.WRONG_EVIDENCE)
