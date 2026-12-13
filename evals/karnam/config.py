"""KARNAM benchmark configuration and path helpers.

KARNAM is the dataset/benchmark name; this adapter keeps every KARNAM-specific
mapping (raw-output schema, matcher aliases, config) isolated from the
dataset-agnostic ``lexeval`` core.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

_EVALS_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = _EVALS_DIR / "data"
CONFIG_DIR = _EVALS_DIR / "config"
FIXTURES_DIR = _EVALS_DIR / "fixtures"

DEFAULT_DATASET_PATH = DATA_DIR / "karnam_v1.jsonl"
DEFAULT_META_PATH = DATA_DIR / "karnam_v1.meta.json"
DEFAULT_CONFIG_PATH = CONFIG_DIR / "karnam.json"

# The prompt forbids empty evidence; the production parser substitutes this
# fallback quote.  The evaluator must recognize it as a synthetic citation.
SYNTHETIC_FALLBACK_QUOTE = "Derived from meeting transcript."

RISK_LEVELS = ("low", "medium", "high", "critical")


@dataclass(frozen=True, slots=True)
class KarnamConfig:
    """Configuration for a KARNAM evaluation run.

    ``top_k`` is explicit and configurable so evaluation never assumes the
    production service's hardcoded retrieval limit.  A future live run must
    also provide a fresh Qdrant collection name / local path per run so that
    chunk/point IDs (which omit ``matter_id``) cannot collide across matters.
    """

    dataset_path: Path = DEFAULT_DATASET_PATH
    top_k: int = 10
    risk_levels: tuple[str, ...] = RISK_LEVELS
    confidence_min: float = 0.0
    confidence_max: float = 1.0
    fallback_quote: str = SYNTHETIC_FALLBACK_QUOTE
    collection_name: str | None = None
    local_path: str | None = None


def load_config(path: Path | str | None = None) -> KarnamConfig:
    """Load a :class:`KarnamConfig` from a JSON file, or return defaults."""
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        return KarnamConfig()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    risk_levels = tuple(raw.get("risk_levels", list(RISK_LEVELS)))
    dataset_raw = raw.get("dataset_path", str(DEFAULT_DATASET_PATH))
    dataset_path = Path(dataset_raw)
    if not dataset_path.is_absolute():
        dataset_path = DATA_DIR / dataset_path
    return KarnamConfig(
        dataset_path=dataset_path,
        top_k=int(raw.get("top_k", 10)),
        risk_levels=risk_levels,
        confidence_min=float(raw.get("confidence_min", 0.0)),
        confidence_max=float(raw.get("confidence_max", 1.0)),
        fallback_quote=raw.get("fallback_quote", SYNTHETIC_FALLBACK_QUOTE),
        collection_name=raw.get("collection_name"),
        local_path=raw.get("local_path"),
    )
