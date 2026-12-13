"""Regression tests for citation/claim metric semantics.

These verify the separation of source integrity (citation_integrity_rate),
claim support (citation_correct_rate) and unknown/unmatched claims
(unmatched_claim_rate vs unsupported_claim_rate), using paraphrased but
verbatim-cited claims.  No aliases are fitted to any model output.
"""

from __future__ import annotations

import json

import pytest

from evals.karnam.config import load_config
from evals.karnam.evaluate import evaluate_case
from lexeval.enums import ClaimKind
from lexeval.enums import FailureReason
from lexeval.enums import ResultStatus
from lexeval.metrics import evaluate_claim
from lexeval.results import PredictedClaim
from lexeval.results import PredictedEvidence
from lexeval.results import ReplayRecord

_CONFIG = load_config()


def test_paraphrased_claim_with_verbatim_citation_is_unmatched_not_wrong(case_by_id) -> None:
    case = case_by_id("karnam-en-003")
    result = evaluate_claim(
        PredictedClaim(
            kind=ClaimKind.RISK,
            title="Secrecy duty",
            description="The duty of secrecy applies to the shared information",
            evidence=(
                PredictedEvidence("transcript", "The confidentiality obligation lasts five years."),
            ),
        ),
        case,
    )
    assert result.matched_claim_id is None
    assert result.is_unmatched is True
    assert result.is_unsupported is False
    assert FailureReason.WRONG_EVIDENCE not in result.reasons
    assert result.citations[0].is_integral is True
    assert result.citations[0].supports_claim is None


def _paraphrased_raw() -> str:
    return json.dumps({
        "summary": "x",
        "risks": [{
            "title": "Secrecy duty",
            "description": "The duty of secrecy applies to the shared information",
            "level": "medium",
            "confidence": 0.8,
            "evidence": [
                {"source_id": "transcript", "quote": "The confidentiality obligation lasts five years."}
            ],
        }],
        "obligations": [],
        "action_items": [],
    })


def test_citation_metrics_separate_integrity_from_support(case_by_id) -> None:
    case = case_by_id("karnam-en-003")
    replay = ReplayRecord(
        case_id=case.case_id,
        status=ResultStatus.OK,
        raw_output=_paraphrased_raw(),
        retrieved=(),
        top_k=10,
    )
    result = evaluate_case(case, replay, _CONFIG)
    # Real (verbatim) citation -> integrity is 1.0.
    assert result.citation_integrity_rate == pytest.approx(1.0)
    # No matched claim -> support correctness is unscored (None), not 0.0.
    assert result.citation_correct_rate is None
    # The claim is unmatched (unknown support), not a proven fabrication.
    assert result.unmatched_claim_rate == pytest.approx(1.0)
    assert result.unsupported_claim_rate == pytest.approx(0.0)
    assert result.claim_match_coverage == pytest.approx(0.0)


def test_matched_claim_real_but_unsupporting_citation_is_incorrect(case_by_id) -> None:
    case = case_by_id("karnam-en-002")
    raw = json.dumps({
        "summary": "x",
        "risks": [],
        "obligations": [],
        "action_items": [{
            "title": "Verify the payment term",
            "description": "Verify the payment term against the contract",
            "responsible_party": "Counsel",
            "confidence": 0.8,
            "evidence": [
                {"source_id": "contract", "quote": "Payment shall be due within 45 days of invoice."}
            ],
            "due_date": None,
        }],
    })
    result = evaluate_case(
        case,
        ReplayRecord(case_id=case.case_id, status=ResultStatus.OK, raw_output=raw, top_k=10),
        _CONFIG,
    )
    # Matched claim -> correctness is scored; real but unsupporting -> 0.0.
    assert result.claim_match_coverage == pytest.approx(1.0)
    assert result.unmatched_claim_rate == pytest.approx(0.0)
    assert result.citation_integrity_rate == pytest.approx(1.0)
    assert result.citation_correct_rate == pytest.approx(0.0)
    assert result.claims[0].reasons[0] == FailureReason.WRONG_EVIDENCE


def test_fake_citation_is_not_integral_and_not_correct(case_by_id) -> None:
    case = case_by_id("karnam-en-003")
    raw = json.dumps({
        "summary": "x",
        "risks": [{
            "title": "Confidentiality",
            "description": "Confidential information must be protected for five years",
            "level": "medium",
            "confidence": 0.8,
            "evidence": [{"source_id": "made-up-doc", "quote": "some text"}],
        }],
        "obligations": [],
        "action_items": [],
    })
    result = evaluate_case(
        case,
        ReplayRecord(case_id=case.case_id, status=ResultStatus.OK, raw_output=raw, top_k=10),
        _CONFIG,
    )
    assert result.citation_integrity_rate == pytest.approx(0.0)
    assert result.citation_correct_rate == pytest.approx(0.0)
    assert result.claims[0].reasons[0] == FailureReason.FAKE_CITATION
