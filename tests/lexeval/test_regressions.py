"""Regression tests for the Phase 3 audit defects.

These encode the confirmed evaluation bugs (prompt-template leakage, cross-kind
matching, missing gold evidence references, Recall@k denominator) without
fitting aliases or thresholds to any particular model output.
"""

from __future__ import annotations

import pytest

from lexeval.enums import ClaimKind
from lexeval.enums import FailureReason
from lexeval.matching import relevant_evidence
from lexeval.metrics import evaluate_claim
from lexeval.metrics import recall_at_k
from lexeval.results import PredictedClaim
from lexeval.results import PredictedEvidence
from lexeval.results import RetrievalHit

# Phrases from the production prompt's embedded "liability cap" example.
_PROMPT_LEAK_TERMS = (
    "direct damage",
    "consequential loss",
    "consequential damage",
    "liability cap",
    "lost profit",
)


def test_dataset_has_no_prompt_example_leakage(dataset) -> None:
    for case in dataset.cases:
        text = (case.transcript + " " + " ".join(document.text for document in case.corpus)).lower()
        for term in _PROMPT_LEAK_TERMS:
            assert term not in text, (case.case_id, term)


def test_action_item_does_not_match_risk_through_containment(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    result = evaluate_claim(
        PredictedClaim(
            kind=ClaimKind.ACTION_ITEM,
            title="Licence limit",
            description="The licence is limited to 50 concurrent users",
            evidence=(PredictedEvidence("licence", "permits a maximum of 50 concurrent users"),),
        ),
        case,
    )
    # Kind-aware matching must not let the action_item match the gold risk c1.
    assert result.matched_claim_id != "karnam-en-001-c1"


def test_transcript_citation_is_supporting_not_wrong_evidence(case_by_id) -> None:
    case = case_by_id("karnam-en-003")
    result = evaluate_claim(
        PredictedClaim(
            kind=ClaimKind.RISK,
            title="Confidentiality",
            description="Confidential information must be protected for five years",
            evidence=(PredictedEvidence("transcript", "The confidentiality obligation lasts five years."),),
        ),
        case,
    )
    assert result.matched_claim_id == "karnam-en-003-c1"
    assert result.reasons == ()
    assert result.citations[0].supports_claim is True


def test_recall_denominator_en001(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    relevant = relevant_evidence(case)
    assert len(relevant) == 3
    hits = (
        RetrievalHit("t0", "transcript", case.transcript, 1.0),
        RetrievalHit("l0", "licence", "The licence permits a maximum of 50 concurrent users.", 0.68),
    )
    # The single transcript chunk covers two relevant transcript refs.
    assert recall_at_k(hits, relevant, 1) == pytest.approx(2 / 3)
    assert recall_at_k(hits, relevant, 5) == pytest.approx(1.0)
    assert recall_at_k(hits, relevant, 10) == pytest.approx(1.0)


def test_recall_denominator_de001(case_by_id) -> None:
    case = case_by_id("karnam-de-001")
    relevant = relevant_evidence(case)
    assert len(relevant) == 3
    hits = (
        RetrievalHit("t0", "transcript", case.transcript, 1.0),
        RetrievalHit("l0", "lizenz", "Die Lizenz erlaubt maximal 50 gleichzeitige Nutzer.", 0.68),
    )
    assert recall_at_k(hits, relevant, 1) == pytest.approx(2 / 3)
    assert recall_at_k(hits, relevant, 5) == pytest.approx(1.0)


def test_contradicted_claim_still_fails_with_correct_evidence(case_by_id) -> None:
    # Guard: kind-aware + evidence fixes must not regress contradicted claims.
    case = case_by_id("karnam-en-002")
    result = evaluate_claim(
        PredictedClaim(
            kind=ClaimKind.OBLIGATION,
            title="Payment terms",
            description="Payment is due within 30 days",
            evidence=(PredictedEvidence("contract", "Payment shall be due within 45 days of invoice."),),
        ),
        case,
    )
    assert result.reasons[0] == FailureReason.WRONG_INFERENCE_WITH_CORRECT_EVIDENCE
