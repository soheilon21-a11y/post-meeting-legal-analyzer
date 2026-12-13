"""Deterministic lexical matching of predicted claims and evidence.

No LLM-as-judge: matching is pure, deterministic string containment over
normalized text plus golden aliases.  These matchers are suitable only for a
controlled synthetic benchmark whose claim texts are authored to be
lexically matchable; the limitations are documented here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lexeval.normalization import normalize_claim
from lexeval.normalization import normalize_quote

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lexeval.enums import ClaimKind
    from lexeval.schema import Case
    from lexeval.schema import EvidenceRef
    from lexeval.schema import GoldClaim


def _candidate_texts(claim: GoldClaim) -> tuple[str, ...]:
    return (claim.text, *claim.aliases)


def match_claim(
    predicted_text: str,
    claims: Sequence[GoldClaim],
    *,
    kind: ClaimKind | None = None,
) -> GoldClaim | None:
    """Match a predicted claim (title + description) to a golden claim.

    Matching is *kind-aware*: when ``kind`` is supplied, only golden claims of
    the same kind (risk / obligation / action_item) are considered, so a
    predicted action item cannot match a golden risk or obligation merely
    through lexical containment.  Pass ``kind=None`` for kind-agnostic matching.

    A predicted claim matches when its normalized text and the normalized
    golden ``text`` or an alias overlap.  Matches are ranked by strength:

    0. exact match (predicted == golden text/alias),
    1. the golden text/alias is contained in the predicted text (the predicted
       claim states the golden proposition),
    2. the predicted text is contained in the golden text (the prediction is a
       fragment of a longer golden proposition).

    Within a strength class the longer golden text wins (more specific), ties
    broken by dataset order.  This is lexical containment only; negations,
    anaphora and paraphrases beyond the provided aliases are not resolved.
    """
    pred_norm = normalize_claim(predicted_text)
    if not pred_norm:
        return None

    best_key: tuple[int, int, int] | None = None
    best_claim: GoldClaim | None = None
    for order, claim in enumerate(claims):
        if kind is not None and claim.kind != kind:
            continue
        for text in _candidate_texts(claim):
            norm = normalize_claim(text)
            if not norm:
                continue
            if pred_norm == norm:
                strength = 0
            elif norm in pred_norm:
                strength = 1
            elif pred_norm in norm:
                strength = 2
            else:
                continue
            key = (strength, -len(norm), order)
            if best_key is None or key < best_key:
                best_key = key
                best_claim = claim
    return best_claim


def evidence_matches_reference(
    source_id: str,
    quote: str,
    reference: EvidenceRef,
) -> bool:
    """True when *quote* from *source_id* covers *reference*.

    The source id must match and the normalized reference quote must appear as
    a contiguous substring of the normalized candidate quote (so a retrieved
    chunk larger than the exact quote still counts).
    """
    if source_id != reference.source_id:
        return False
    ref_norm = normalize_quote(reference.quote)
    if not ref_norm:
        return False
    return ref_norm in normalize_quote(quote)


def relevant_evidence(case: Case) -> tuple[EvidenceRef, ...]:
    """The canonical retrieval targets for *case*.

    This is the deduplicated union of ``evidence`` references across all gold
    claims (``unsupported`` claims contribute none).  A perfect retriever
    returns exactly this evidence.
    """
    seen: set[tuple[str, str]] = set()
    refs: list[EvidenceRef] = []
    for claim in case.claims:
        for ref in claim.evidence:
            key = (ref.source_id, normalize_quote(ref.quote))
            if key not in seen:
                seen.add(key)
                refs.append(ref)
    return tuple(refs)
