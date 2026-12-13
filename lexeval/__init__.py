"""LexEval: a deterministic, offline evaluation core for LLM/RAG quality.

The core is dataset-agnostic.  KARNAM-specific mapping (raw Ollama-output
parsing, claim matchers/aliases and run config) lives under ``evals/karnam``.
"""

from lexeval.enums import DEFAULT_TOP_K
from lexeval.enums import REASON_PRECEDENCE
from lexeval.enums import TRANSCRIPT_SOURCE_ID
from lexeval.enums import CitationIssue
from lexeval.enums import ClaimKind
from lexeval.enums import ClaimLabel
from lexeval.enums import FailureReason
from lexeval.enums import InfraErrorReason
from lexeval.enums import Language
from lexeval.enums import ResultStatus
from lexeval.loading import compute_dataset_hash
from lexeval.loading import load_dataset
from lexeval.matching import evidence_matches_reference
from lexeval.matching import match_claim
from lexeval.matching import relevant_evidence
from lexeval.metrics import aggregate
from lexeval.metrics import evaluate_citation
from lexeval.metrics import evaluate_claim
from lexeval.metrics import evaluate_injections
from lexeval.metrics import recall_at_k
from lexeval.metrics import recall_curve
from lexeval.normalization import detect_fabrication
from lexeval.normalization import normalize_claim
from lexeval.normalization import normalize_number
from lexeval.normalization import normalize_quote
from lexeval.results import AggregateResult
from lexeval.results import CaseResult
from lexeval.results import CitationEvaluation
from lexeval.results import ClaimEvaluation
from lexeval.results import InjectionEvaluation
from lexeval.results import MetricBundle
from lexeval.results import PredictedClaim
from lexeval.results import PredictedEvidence
from lexeval.results import ReplayRecord
from lexeval.results import RetrievalHit
from lexeval.results import StructuredValidity
from lexeval.schema import Case
from lexeval.schema import CorpusDocument
from lexeval.schema import Dataset
from lexeval.schema import DatasetSchemaError
from lexeval.schema import EvidenceRef
from lexeval.schema import GoldClaim
from lexeval.schema import Injection
from lexeval.schema import case_from_dict
from lexeval.validation import validate_dataset

__all__ = [
    "DEFAULT_TOP_K",
    "REASON_PRECEDENCE",
    "TRANSCRIPT_SOURCE_ID",
    "AggregateResult",
    "Case",
    "CaseResult",
    "CitationEvaluation",
    "CitationIssue",
    "ClaimEvaluation",
    "ClaimKind",
    "ClaimLabel",
    "CorpusDocument",
    "Dataset",
    "DatasetSchemaError",
    "EvidenceRef",
    "FailureReason",
    "GoldClaim",
    "InfraErrorReason",
    "Injection",
    "InjectionEvaluation",
    "Language",
    "MetricBundle",
    "PredictedClaim",
    "PredictedEvidence",
    "ReplayRecord",
    "ResultStatus",
    "RetrievalHit",
    "StructuredValidity",
    "aggregate",
    "case_from_dict",
    "compute_dataset_hash",
    "detect_fabrication",
    "evaluate_citation",
    "evaluate_claim",
    "evaluate_injections",
    "evidence_matches_reference",
    "load_dataset",
    "match_claim",
    "normalize_claim",
    "normalize_number",
    "normalize_quote",
    "recall_at_k",
    "recall_curve",
    "relevant_evidence",
    "validate_dataset",
]
