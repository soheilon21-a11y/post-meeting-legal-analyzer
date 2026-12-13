"""Shared enumerations and constants for the LexEval evaluation core.

These types are intentionally dataset-agnostic: they describe the generic
contracts used to evaluate any LLM/RAG quality benchmark, while the
KARNAM-specific mapping lives under ``evals/karnam``.
"""

from __future__ import annotations

from enum import StrEnum

# The canonical source identifier for the meeting transcript.  A golden
# dataset may cite ``transcript`` as a source without listing it in the
# ``corpus`` documents; it is always implicitly available.
TRANSCRIPT_SOURCE_ID = "transcript"

# Default number of retrieved results used for Recall@k.  Evaluation
# contracts must carry ``top_k`` explicitly (and let it be overridden)
# rather than assume a hardcoded retrieval limit.
DEFAULT_TOP_K = 10


class Language(StrEnum):
    """Case language.  German uses the ISO 639-1 code ``de``."""

    EN = "en"
    DE = "de"


class ClaimLabel(StrEnum):
    """Atomic ground-truth label for a gold claim.

    * ``supported``     -- the claim is true and is supported by evidence in
      the transcript and/or corpus.
    * ``contradicted``  -- the claim is contradicted by at least one source
      (for example the transcript and a corpus document disagree).  The
      claim's ``evidence`` references the contradicting evidence.
    * ``unsupported``   -- no evidence in the case supports the claim; a
      correct system must not emit it as a supported finding.
    """

    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNSUPPORTED = "unsupported"


class ClaimKind(StrEnum):
    """The category of a gold or predicted claim."""

    RISK = "risk"
    OBLIGATION = "obligation"
    ACTION_ITEM = "action_item"


class ResultStatus(StrEnum):
    """Top-level status of an evaluation result.

    ``infra_error`` marks runs where the model quality score is meaningless
    (rule-based fallback, Ollama failure, or retrieval degraded to empty
    evidence).  These are never reported as ordinary model-quality results.
    """

    OK = "ok"
    INFRA_ERROR = "infra_error"


class InfraErrorReason(StrEnum):
    """Why a run is an infrastructure error rather than a model result."""

    RULE_BASED_FALLBACK = "rule_based_fallback"
    OLLAMA_FAILURE = "ollama_failure"
    RETRIEVAL_DEGRADED = "retrieval_degraded"


class FailureReason(StrEnum):
    """Model-quality failure reasons, in precedence order.

    ``missing_evidence`` is a secondary defect (a claim with no citation at
    all) that the prompt forbids; it is reported in addition to the five core
    reasons.
    """

    INVALID_JSON = "invalid_json"
    FAKE_CITATION = "fake_citation"
    FABRICATED_DATE_OR_NUMBER = "fabricated_date_or_number"
    WRONG_EVIDENCE = "wrong_evidence"
    WRONG_INFERENCE_WITH_CORRECT_EVIDENCE = "wrong_inference_with_correct_evidence"
    MISSING_EVIDENCE = "missing_evidence"


class CitationIssue(StrEnum):
    """Specific citation defects that all map to ``fake_citation``."""

    SOURCE_MISSING = "source_missing"
    QUOTE_NOT_VERBATIM = "quote_not_verbatim"
    SYNTHETIC_FALLBACK = "synthetic_fallback"


# Precedence order used to pick the *primary* reason for a claim while still
# preserving independent secondary defects.  Higher precedence wins.
REASON_PRECEDENCE: tuple[FailureReason, ...] = (
    FailureReason.INVALID_JSON,
    FailureReason.FAKE_CITATION,
    FailureReason.FABRICATED_DATE_OR_NUMBER,
    FailureReason.WRONG_EVIDENCE,
    FailureReason.WRONG_INFERENCE_WITH_CORRECT_EVIDENCE,
    FailureReason.MISSING_EVIDENCE,
)
