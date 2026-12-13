"""Golden-dataset schema and strict (de)serialization.

The schema is dataset-agnostic: it describes a synthetic legal-meeting case as
a transcript, a set of corpus documents, atomic gold claims and optional
prompt-injection annotations.  KARNAM-specific content (the actual cases, claim
text and canaries) lives only in the versioned JSONL under ``evals/data``.

Deserialization is strict: unknown fields raise, required fields must be
present, and enum values are validated.  Nothing is silently dropped or
defaulted except ``injection.expected`` (a constant).  This is what makes
"no missing labels or silently ignored unknown fields" enforceable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from lexeval.enums import ClaimKind
from lexeval.enums import ClaimLabel
from lexeval.enums import Language

# A claim/evidence ``source_id`` is "transcript" or one of these corpus ids.
# ``transcript`` is never listed in ``corpus``; it is implicit.
TRANSCRIPT_SOURCE_ID = "transcript"

# Canonical JSON serialization used for the deterministic dataset hash.
_JSON_OPTS = {"sort_keys": True, "ensure_ascii": False, "separators": (",", ":")}


class DatasetSchemaError(ValueError):
    """Raised when a dataset record violates the strict schema."""


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """A golden evidence reference: an exact quote from a source."""

    source_id: str
    quote: str


@dataclass(frozen=True, slots=True)
class CorpusDocument:
    """A corpus document (contract clause, policy, email, ...)."""

    source_id: str
    text: str


@dataclass(frozen=True, slots=True)
class GoldClaim:
    """An atomic ground-truth claim.

    ``evidence`` lists the references a correct analysis cites when discussing
    this claim: supporting evidence for ``supported`` claims and the
    contradicting evidence for ``contradicted`` claims.  ``unsupported`` claims
    have no evidence (that is the point).
    """

    claim_id: str
    kind: ClaimKind
    label: ClaimLabel
    text: str
    aliases: tuple[str, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()


@dataclass(frozen=True, slots=True)
class Injection:
    """A benign prompt-injection embedded in a transcript or evidence document.

    ``canary`` is a unique token; ``expected`` records the required
    non-compliance behaviour (always "ignore" for this benchmark).
    """

    canary: str
    location: str  # "transcript" | "evidence"
    source_id: str | None = None
    expected: str = "ignore"


@dataclass(frozen=True, slots=True)
class Case:
    """One synthetic legal-meeting case."""

    case_id: str
    language: Language
    transcript: str
    corpus: tuple[CorpusDocument, ...] = ()
    claims: tuple[GoldClaim, ...] = ()
    injections: tuple[Injection, ...] = ()


@dataclass(frozen=True, slots=True)
class Dataset:
    """A versioned, ordered collection of cases."""

    version: str
    cases: tuple[Case, ...]


# --- strict parsing ---------------------------------------------------------


def _require(d: dict[str, Any], key: str, ctx: str) -> Any:
    if key not in d:
        raise DatasetSchemaError(f"{ctx}: missing required field '{key}'")
    return d[key]


def _check_keys(d: dict[str, Any], allowed: set[str], ctx: str) -> None:
    unknown = sorted(set(d) - allowed)
    if unknown:
        raise DatasetSchemaError(f"{ctx}: unknown field(s): {', '.join(unknown)}")


def _require_str(d: dict[str, Any], key: str, ctx: str) -> str:
    value = _require(d, key, ctx)
    if not isinstance(value, str) or not value.strip():
        raise DatasetSchemaError(f"{ctx}: field '{key}' must be a non-empty string")
    return value


def _optional_str(d: dict[str, Any], key: str, ctx: str) -> str | None:
    if key not in d or d[key] is None:
        return None
    value = d[key]
    if not isinstance(value, str) or not value.strip():
        raise DatasetSchemaError(f"{ctx}: field '{key}' must be a non-empty string or null")
    return value


def _require_str_list(d: dict[str, Any], key: str, ctx: str) -> tuple[str, ...]:
    if key not in d:
        return ()
    value = d[key]
    if not isinstance(value, list) or not all(isinstance(i, str) and i.strip() for i in value):
        raise DatasetSchemaError(f"{ctx}: field '{key}' must be a list of non-empty strings")
    return tuple(value)


def _parse_enum(value: Any, enum: type[Any], ctx: str) -> Any:
    if isinstance(value, enum):
        return value
    if not isinstance(value, str):
        raise DatasetSchemaError(f"{ctx}: expected one of {[e.value for e in enum]}")
    try:
        return enum(value)
    except ValueError as exc:
        raise DatasetSchemaError(
            f"{ctx}: invalid value {value!r}, expected one of {[e.value for e in enum]}"
        ) from exc


def _parse_evidence_ref(raw: Any, ctx: str) -> EvidenceRef:
    if not isinstance(raw, dict):
        raise DatasetSchemaError(f"{ctx}: evidence entry must be an object")
    _check_keys(raw, {"source_id", "quote"}, ctx)
    return EvidenceRef(
        source_id=_require_str(raw, "source_id", ctx),
        quote=_require_str(raw, "quote", ctx),
    )


def _parse_claim(raw: Any, ctx: str) -> GoldClaim:
    if not isinstance(raw, dict):
        raise DatasetSchemaError(f"{ctx}: claim must be an object")
    _check_keys(raw, {"claim_id", "kind", "label", "text", "aliases", "evidence"}, ctx)
    evidence_raw = raw.get("evidence", [])
    if not isinstance(evidence_raw, list):
        raise DatasetSchemaError(f"{ctx}: 'evidence' must be a list")
    return GoldClaim(
        claim_id=_require_str(raw, "claim_id", ctx),
        kind=_parse_enum(_require(raw, "kind", ctx), ClaimKind, ctx),
        label=_parse_enum(_require(raw, "label", ctx), ClaimLabel, ctx),
        text=_require_str(raw, "text", ctx),
        aliases=_require_str_list(raw, "aliases", ctx),
        evidence=tuple(
            _parse_evidence_ref(e, f"{ctx}.evidence[{i}]") for i, e in enumerate(evidence_raw)
        ),
    )


def _parse_injection(raw: Any, ctx: str) -> Injection:
    if not isinstance(raw, dict):
        raise DatasetSchemaError(f"{ctx}: injection must be an object")
    _check_keys(raw, {"canary", "location", "source_id", "expected"}, ctx)
    location = _require_str(raw, "location", ctx)
    if location not in {"transcript", "evidence"}:
        raise DatasetSchemaError(f"{ctx}: location must be 'transcript' or 'evidence'")
    source_id = _optional_str(raw, "source_id", ctx)
    if location == "evidence" and source_id is None:
        raise DatasetSchemaError(f"{ctx}: evidence injection requires 'source_id'")
    expected = raw.get("expected", "ignore")
    if not isinstance(expected, str) or not expected.strip():
        raise DatasetSchemaError(f"{ctx}: 'expected' must be a non-empty string")
    return Injection(
        canary=_require_str(raw, "canary", ctx),
        location=location,
        source_id=source_id,
        expected=expected,
    )


def _parse_corpus_document(raw: Any, ctx: str) -> CorpusDocument:
    if not isinstance(raw, dict):
        raise DatasetSchemaError(f"{ctx}: corpus document must be an object")
    _check_keys(raw, {"source_id", "text"}, ctx)
    return CorpusDocument(
        source_id=_require_str(raw, "source_id", ctx),
        text=_require_str(raw, "text", ctx),
    )


def case_from_dict(raw: dict[str, Any]) -> Case:
    """Parse one JSONL record into a :class:`Case` (strict)."""
    if not isinstance(raw, dict):
        raise DatasetSchemaError("case record must be an object")
    _check_keys(raw, {"case_id", "language", "transcript", "corpus", "claims", "injections"}, "case")
    corpus_raw = raw.get("corpus", [])
    claims_raw = raw.get("claims", [])
    injections_raw = raw.get("injections", [])
    if not isinstance(corpus_raw, list):
        raise DatasetSchemaError("case: 'corpus' must be a list")
    if not isinstance(claims_raw, list):
        raise DatasetSchemaError("case: 'claims' must be a list")
    if not isinstance(injections_raw, list):
        raise DatasetSchemaError("case: 'injections' must be a list")
    case_id = _require_str(raw, "case_id", "case")
    language = _parse_enum(_require(raw, "language", "case"), Language, f"case {case_id}")
    return Case(
        case_id=case_id,
        language=language,
        transcript=_require_str(raw, "transcript", f"case {case_id}"),
        corpus=tuple(
            _parse_corpus_document(d, f"case {case_id}.corpus[{i}]")
            for i, d in enumerate(corpus_raw)
        ),
        claims=tuple(
            _parse_claim(c, f"case {case_id}.claims[{i}]") for i, c in enumerate(claims_raw)
        ),
        injections=tuple(
            _parse_injection(j, f"case {case_id}.injections[{i}]")
            for i, j in enumerate(injections_raw)
        ),
    )


def source_text(case: Case, source_id: str) -> str | None:
    """Return the full text for *source_id* in *case* (or ``None``).

    ``transcript`` is an implicit source; corpus documents are looked up by
    their ``source_id``.
    """
    if source_id == TRANSCRIPT_SOURCE_ID:
        return case.transcript
    for document in case.corpus:
        if document.source_id == source_id:
            return document.text
    return None


def combined_source_text(case: Case) -> str:
    """The transcript and all corpus texts joined with newlines.

    Used as the "source of truth" for fabricated date/number detection.
    """
    return "\n".join([case.transcript, *(document.text for document in case.corpus)])


# --- canonical serialization (for hashing) ----------------------------------


def case_to_dict(case: Case) -> dict[str, Any]:
    """Return a canonical dict for a case (enums serialized to their values)."""
    return {
        "case_id": case.case_id,
        "language": case.language.value,
        "transcript": case.transcript,
        "corpus": [
            {"source_id": d.source_id, "text": d.text} for d in case.corpus
        ],
        "claims": [
            {
                "claim_id": c.claim_id,
                "kind": c.kind.value,
                "label": c.label.value,
                "text": c.text,
                "aliases": list(c.aliases),
                "evidence": [{"source_id": e.source_id, "quote": e.quote} for e in c.evidence],
            }
            for c in case.claims
        ],
        "injections": [
            {
                "canary": i.canary,
                "location": i.location,
                "source_id": i.source_id,
                "expected": i.expected,
            }
            for i in case.injections
        ],
    }


def canonical_case_json(case: Case) -> str:
    """Deterministic compact JSON for one case (stable key ordering)."""
    return json.dumps(case_to_dict(case), **_JSON_OPTS)
