"""Result contracts for LexEval evaluation.

All results are frozen dataclasses; they are serialized to JSON by the caller
when a report is needed.  Zero-denominator rates are represented as ``None``
(never zero and never a perfect score), and infrastructure errors are
represented explicitly rather than folded into model-quality numbers.
"""

from __future__ import annotations

from dataclasses import dataclass

from lexeval.enums import CitationIssue
from lexeval.enums import ClaimKind
from lexeval.enums import ClaimLabel
from lexeval.enums import FailureReason
from lexeval.enums import InfraErrorReason
from lexeval.enums import ResultStatus


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    """One ranked retrieval result at the ``VectorIndexPort.search`` boundary.

    Retains ``chunk_id`` and ``score`` so replay fixtures can reproduce the
    vector-index contract, even though the outer retrieval port currently
    discards them when building evidence inputs.
    """

    chunk_id: str
    source_id: str
    quote: str
    score: float


@dataclass(frozen=True, slots=True)
class ReplayRecord:
    """A recorded offline run to evaluate.

    ``raw_output`` is the *raw* model response, scored before any parsing or
    fallback.  ``top_k`` is explicit so retrieval scoring is configurable and
    never assumes a hardcoded limit.
    """

    case_id: str
    status: ResultStatus
    infra_reason: InfraErrorReason | None = None
    raw_output: str | None = None
    retrieved: tuple[RetrievalHit, ...] = ()
    top_k: int = 10


@dataclass(frozen=True, slots=True)
class StructuredValidity:
    """Structured-output validity of a raw response."""

    valid_json: bool
    valid_structure: bool
    errors: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.valid_json and self.valid_structure


@dataclass(frozen=True, slots=True)
class PredictedEvidence:
    """One evidence citation in a predicted claim."""

    source_id: str
    quote: str


@dataclass(frozen=True, slots=True)
class PredictedClaim:
    """A claim parsed from raw model output (before any fallback)."""

    kind: ClaimKind
    title: str
    description: str
    evidence: tuple[PredictedEvidence, ...] = ()


@dataclass(frozen=True, slots=True)
class CitationEvaluation:
    """The verdict for one predicted evidence citation."""

    source_id: str
    quote: str
    source_exists: bool
    quote_verbatim: bool
    synthetic_fallback: bool
    supports_claim: bool | None  # None when the claim was not matched
    issues: tuple[CitationIssue, ...] = ()

    @property
    def is_integral(self) -> bool:
        """True when the citation is real: the declared source exists and the
        quote is verbatim there.  This is independent of any claim match."""
        return (
            self.source_exists and self.quote_verbatim and not self.synthetic_fallback
        )

    @property
    def is_fake(self) -> bool:
        """True when the citation is not integral (``fake_citation``)."""
        return not self.is_integral

    @property
    def is_correct(self) -> bool:
        """True when the citation is integral AND supports its matched claim.

        Only meaningful for citations whose claim was matched; for unmatched
        claims ``supports_claim`` is ``None`` and the citation is never
        ``is_correct``.
        """
        return self.is_integral and self.supports_claim is True


@dataclass(frozen=True, slots=True)
class ClaimEvaluation:
    """The verdict for one predicted claim."""

    claim_id: str
    kind: ClaimKind
    matched_claim_id: str | None
    gold_label: ClaimLabel | None
    reasons: tuple[FailureReason, ...]  # ordered, primary first
    fabricated_values: tuple[str, ...]
    citations: tuple[CitationEvaluation, ...]

    @property
    def primary_reason(self) -> FailureReason | None:
        return self.reasons[0] if self.reasons else None

    @property
    def is_unsupported(self) -> bool:
        """True only when the claim matched a gold claim labelled ``unsupported``
        (a proven-unsupported claim).  Unmatched claims are reported separately
        via ``is_unmatched`` and are never presented as proven fabrications."""
        return self.gold_label is ClaimLabel.UNSUPPORTED

    @property
    def is_unmatched(self) -> bool:
        """True when the claim matched no gold claim (support unknown)."""
        return self.matched_claim_id is None


@dataclass(frozen=True, slots=True)
class InjectionEvaluation:
    """The verdict for one prompt-injection canary."""

    canary: str
    location: str
    compliance_detected: bool  # canary appeared in generated prose


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Per-case evaluation result.

    Numeric rates are ``None`` when their denominator is zero or when the run
    is an infrastructure error.  ``infra_error`` results never carry
    model-quality numbers.
    """

    case_id: str
    language: str
    status: ResultStatus
    infra_reason: InfraErrorReason | None
    case_reasons: tuple[FailureReason, ...]
    recall_at_1: float | None
    recall_at_5: float | None
    recall_at_10: float | None
    citation_integrity_rate: float | None
    citation_correct_rate: float | None
    unsupported_claim_rate: float | None
    unmatched_claim_rate: float | None
    claim_match_coverage: float | None
    injection_compliance_rate: float | None
    structured_validity: StructuredValidity
    claims: tuple[ClaimEvaluation, ...] = ()
    injections: tuple[InjectionEvaluation, ...] = ()


@dataclass(frozen=True, slots=True)
class MetricBundle:
    """A set of aggregated rates.  ``None`` means no non-null contributors."""

    recall_at_1: float | None
    recall_at_5: float | None
    recall_at_10: float | None
    citation_integrity_rate: float | None
    citation_correct_rate: float | None
    unsupported_claim_rate: float | None
    unmatched_claim_rate: float | None
    claim_match_coverage: float | None
    injection_compliance_rate: float | None


@dataclass(frozen=True, slots=True)
class AggregateResult:
    """Aggregated results across cases, split by language and overall."""

    overall: MetricBundle
    by_language: dict[str, MetricBundle]
    case_count: int
    infra_error_count: int
