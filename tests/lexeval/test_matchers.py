"""Claim and evidence matching tests (English and German)."""

from __future__ import annotations

from lexeval.enums import ClaimKind
from lexeval.enums import ClaimLabel
from lexeval.matching import evidence_matches_reference
from lexeval.matching import match_claim
from lexeval.schema import EvidenceRef
from lexeval.schema import GoldClaim


def test_match_claim_english_exact(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("The licence is limited to 50 concurrent users", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_english_via_alias(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("concurrent user limit", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_german_exact(case_by_id) -> None:
    case = case_by_id("karnam-de-001")
    matched = match_claim("Die Lizenz ist auf 50 gleichzeitige Nutzer begrenzt", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-de-001-c1"


def test_match_claim_is_case_insensitive_and_ignores_punctuation(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    matched = match_claim("the licence is limited to 50 concurrent users!", case.claims)
    assert matched is not None
    assert matched.claim_id == "karnam-en-001-c1"


def test_match_claim_returns_none_when_no_match(case_by_id) -> None:
    case = case_by_id("karnam-en-001")
    assert match_claim("The parties must obtain export permits", case.claims) is None


def test_match_claim_is_kind_aware() -> None:
    # A predicted action_item must not match a gold risk/obligation merely
    # through lexical containment (regression for cross-kind matching).
    claims = (
        GoldClaim(
            claim_id="r1",
            kind=ClaimKind.RISK,
            label=ClaimLabel.SUPPORTED,
            text="Payment term",
            aliases=("payment term",),
        ),
        GoldClaim(
            claim_id="a1",
            kind=ClaimKind.ACTION_ITEM,
            label=ClaimLabel.SUPPORTED,
            text="Schedule a follow-up",
            aliases=("follow-up",),
        ),
    )
    # Kind-agnostic matching still finds the risk.
    assert match_claim("Payment term", claims).claim_id == "r1"
    # Kind-aware matching excludes cross-kind candidates.
    assert match_claim("Payment term", claims, kind=ClaimKind.ACTION_ITEM) is None
    assert match_claim("Schedule a follow-up", claims, kind=ClaimKind.ACTION_ITEM).claim_id == "a1"


def test_evidence_matches_reference_exact_and_substring() -> None:
    ref = EvidenceRef(source_id="licence", quote="permits a maximum of 50 concurrent users")
    assert evidence_matches_reference("licence", "permits a maximum of 50 concurrent users", ref)
    # A retrieved chunk larger than the exact quote still matches.
    assert evidence_matches_reference(
        "licence", "The licence permits a maximum of 50 concurrent users.", ref
    )


def test_evidence_matches_reference_wrong_source_or_quote() -> None:
    ref = EvidenceRef(source_id="licence", quote="permits a maximum of 50 concurrent users")
    assert not evidence_matches_reference("policy", "permits a maximum of 50 concurrent users", ref)
    assert not evidence_matches_reference("licence", "unrelated wording", ref)
