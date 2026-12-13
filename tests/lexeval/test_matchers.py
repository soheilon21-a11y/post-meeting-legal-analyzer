"""Claim and evidence matching tests (English and German)."""

from __future__ import annotations

from lexeval.matching import evidence_matches_reference
from lexeval.matching import match_claim
from lexeval.schema import EvidenceRef


def test_match_claim_english_exact(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("Liability is capped at direct damages", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_english_via_alias(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("Liability cap", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_german_exact(case_by_id) -> None:
    case = case_by_id("karnam-de-001")
    matched = match_claim("Haftung ist auf unmittelbare Schäden begrenzt", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-de-001-c1"


def test_match_claim_is_case_insensitive_and_ignores_punctuation(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("liability is capped at direct damages!", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_returns_none_when_no_match(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    assert match_claim("The parties must obtain export licences", case.claims) is None


def test_evidence_matches_reference_exact_and_substring() -> None:
    ref = EvidenceRef(source_id="contract", quote="limited to direct damages")
    assert evidence_matches_reference("contract", "limited to direct damages", ref)
    # A retrieved chunk larger than the exact quote still matches.
    assert evidence_matches_reference(
        "contract", "The supplier's total liability is limited to direct damages.", ref
    )


def test_evidence_matches_reference_wrong_source_or_quote() -> None:
    ref = EvidenceRef(source_id="contract", quote="limited to direct damages")
    assert not evidence_matches_reference("policy", "limited to direct damages", ref)
    assert not evidence_matches_reference("contract", "unrelated wording", ref)
