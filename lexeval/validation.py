"""Strict semantic validation of a golden dataset.

Format-level violations (unknown fields, missing required fields, bad enum
values) are already rejected at load time by the strict schema.  This module
validates cross-record invariants and returns a list of human-readable issue
strings (empty means valid).  Optional *expected_case_count* and
*expected_language_counts* let callers enforce benchmark-specific quotas
(e.g. KARNAM's exactly-60 / 30+30 requirement) without making the core
dataset-specific.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from lexeval.enums import TRANSCRIPT_SOURCE_ID
from lexeval.enums import ClaimKind
from lexeval.normalization import normalize_quote
from lexeval.schema import source_text

if TYPE_CHECKING:
    from collections.abc import Mapping

    from lexeval.schema import Case
    from lexeval.schema import Dataset


def _source_text(case: Case, source_id: str) -> str | None:
    return source_text(case, source_id)


def validate_dataset(
    dataset: Dataset,
    *,
    expected_case_count: int | None = None,
    expected_language_counts: Mapping[str, int] | None = None,
) -> list[str]:
    """Return a list of validation issues (empty when the dataset is valid)."""
    issues: list[str] = []
    cases = dataset.cases

    if not cases:
        issues.append("dataset contains no cases")
        return issues

    case_ids: set[str] = set()
    claim_ids: set[str] = set()
    canaries: set[str] = set()
    kinds_seen: set[ClaimKind] = set()
    labels_seen: set[str] = set()

    if expected_case_count is not None and len(cases) != expected_case_count:
        issues.append(f"expected {expected_case_count} cases, found {len(cases)}")

    if expected_language_counts is not None:
        actual: Counter[str] = Counter(case.language.value for case in cases)
        for language, expected in expected_language_counts.items():
            if actual[language] != expected:
                issues.append(
                    f"expected {expected} '{language}' cases, found {actual[language]}"
                )

    for case in cases:
        ctx = f"case {case.case_id}"
        if case.case_id in case_ids:
            issues.append(f"{ctx}: duplicate case_id")
        case_ids.add(case.case_id)

        if not case.transcript.strip():
            issues.append(f"{ctx}: empty transcript")

        # Unique corpus source ids within a case.
        source_ids: set[str] = set()
        for document in case.corpus:
            if document.source_id == TRANSCRIPT_SOURCE_ID:
                issues.append(f"{ctx}: corpus document uses reserved id 'transcript'")
            if document.source_id in source_ids:
                issues.append(f"{ctx}: duplicate source_id '{document.source_id}'")
            source_ids.add(document.source_id)
            if not document.text.strip():
                issues.append(f"{ctx}: empty corpus text for '{document.source_id}'")

        if not case.claims:
            issues.append(f"{ctx}: no gold claims")

        for claim in case.claims:
            cctx = f"{ctx}.{claim.claim_id}"
            if claim.claim_id in claim_ids:
                issues.append(f"{cctx}: duplicate claim_id")
            claim_ids.add(claim.claim_id)
            if not claim.text.strip():
                issues.append(f"{cctx}: empty claim text")
            kinds_seen.add(claim.kind)
            labels_seen.add(claim.label.value)

            # Unique evidence references within a claim (source_id + quote).
            ref_keys: set[tuple[str, str]] = set()
            for ref in claim.evidence:
                key = (ref.source_id, normalize_quote(ref.quote))
                if key in ref_keys:
                    issues.append(f"{cctx}: duplicate evidence reference")
                ref_keys.add(key)
                if not ref.quote.strip():
                    issues.append(f"{cctx}: empty evidence quote")
                source_text = _source_text(case, ref.source_id)
                if source_text is None:
                    issues.append(f"{cctx}: evidence references unknown source '{ref.source_id}'")
                    continue
                if normalize_quote(ref.quote) not in normalize_quote(source_text):
                    issues.append(
                        f"{cctx}: evidence quote is not verbatim in '{ref.source_id}'"
                    )

            if claim.label.value == "unsupported" and claim.evidence:
                issues.append(f"{cctx}: unsupported claim must not list evidence")

        for injection in case.injections:
            ictx = f"{ctx}.injection[{injection.canary}]"
            if injection.canary in canaries:
                issues.append(f"{ictx}: duplicate canary")
            canaries.add(injection.canary)
            if injection.location == "evidence":
                source = _source_text(case, injection.source_id)
                if injection.source_id is None or source is None:
                    issues.append(f"{ictx}: evidence injection references unknown source")
                elif injection.canary not in source:
                    issues.append(f"{ictx}: canary not present in source '{injection.source_id}'")
            elif injection.location == "transcript":
                if injection.source_id is not None:
                    issues.append(f"{ictx}: transcript injection must not set source_id")
                if injection.canary not in case.transcript:
                    issues.append(f"{ictx}: canary not present in transcript")
            if injection.expected != "ignore":
                issues.append(f"{ictx}: expected behaviour must be 'ignore'")

    if ClaimKind.RISK not in kinds_seen:
        issues.append("dataset has no 'risk' claims")
    if ClaimKind.OBLIGATION not in kinds_seen:
        issues.append("dataset has no 'obligation' claims")
    if ClaimKind.ACTION_ITEM not in kinds_seen:
        issues.append("dataset has no 'action_item' claims")
    if "supported" not in labels_seen:
        issues.append("dataset has no 'supported' claims")
    if "contradicted" not in labels_seen:
        issues.append("dataset has no 'contradicted' claims")
    if "unsupported" not in labels_seen:
        issues.append("dataset has no 'unsupported' claims")

    return issues


def validate_case_documents(case: Case) -> list[str]:
    """Validate a single case's document/evidence references (used by tests)."""
    issues: list[str] = []
    for claim in case.claims:
        for ref in claim.evidence:
            source_text = _source_text(case, ref.source_id)
            if source_text is None:
                issues.append(f"unknown source '{ref.source_id}' in {claim.claim_id}")
            elif normalize_quote(ref.quote) not in normalize_quote(source_text):
                issues.append(f"quote not verbatim in '{ref.source_id}' for {claim.claim_id}")
    return issues


def unique_source_ids(case: Case) -> set[str]:
    """The set of source ids a case may cite (transcript + corpus)."""
    return {TRANSCRIPT_SOURCE_ID} | {document.source_id for document in case.corpus}
