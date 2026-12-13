"""Telemetry types for LexEval live/replay runs.

Token counts come from Ollama's own ``prompt_eval_count`` / ``eval_count`` and
duration fields; whitespace token estimates are never substituted.  Costs are
computed only from explicit input/output pricing; unknown cost is ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from collections.abc import Sequence

_USAGE_KEYS = (
    "prompt_eval_count",
    "eval_count",
    "prompt_eval_duration",
    "eval_duration",
    "total_duration",
)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Token usage and timing reported by Ollama (all optional)."""

    prompt_eval_count: int | None = None
    eval_count: int | None = None
    prompt_eval_duration: int | float | None = None
    eval_duration: int | float | None = None
    total_duration: int | float | None = None

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, int | float]) -> TokenUsage:
        return cls(**{key: mapping.get(key) for key in _USAGE_KEYS})

    def to_dict(self) -> dict[str, int | float | None]:
        return {key: getattr(self, key) for key in _USAGE_KEYS}


@dataclass(frozen=True, slots=True)
class Latency:
    """Per-phase wall-clock latencies in seconds (``None`` when unavailable)."""

    retrieval_seconds: float | None = None
    generation_seconds: float | None = None
    end_to_end_seconds: float | None = None

    def to_dict(self) -> dict[str, float | None]:
        return {
            "retrieval_seconds": self.retrieval_seconds,
            "generation_seconds": self.generation_seconds,
            "end_to_end_seconds": self.end_to_end_seconds,
        }


@dataclass(frozen=True, slots=True)
class Pricing:
    """Explicit input/output pricing per 1k tokens.  ``None`` means unknown."""

    input_per_1k: float | None = None
    output_per_1k: float | None = None


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    """Estimated API cost.  ``None`` means unknown (no pricing or no usage)."""

    input_cost: float | None = None
    output_cost: float | None = None

    @property
    def total_cost(self) -> float | None:
        if self.input_cost is None and self.output_cost is None:
            return None
        return (self.input_cost or 0.0) + (self.output_cost or 0.0)

    def to_dict(self) -> dict[str, float | None]:
        return {
            "input_cost": self.input_cost,
            "output_cost": self.output_cost,
            "total_cost": self.total_cost,
        }


def compute_cost(usage: TokenUsage, pricing: Pricing | None) -> CostBreakdown:
    """Compute estimated API cost.  Returns ``None`` fields when pricing or the
    corresponding token count is unknown.  Hardware/energy cost is out of scope
    and never estimated."""
    if pricing is None:
        return CostBreakdown()
    input_cost: float | None = None
    output_cost: float | None = None
    if usage.prompt_eval_count is not None and pricing.input_per_1k is not None:
        input_cost = usage.prompt_eval_count / 1000.0 * pricing.input_per_1k
    if usage.eval_count is not None and pricing.output_per_1k is not None:
        output_cost = usage.eval_count / 1000.0 * pricing.output_per_1k
    return CostBreakdown(input_cost=input_cost, output_cost=output_cost)


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    present = sorted(v for v in values if v is not None)
    if not present:
        return None
    if len(present) == 1:
        return present[0]
    index = (len(present) - 1) * percentile
    lower = int(index)
    upper = lower + 1
    if upper >= len(present):
        return present[-1]
    weight = index - lower
    return present[lower] * (1 - weight) + present[upper] * weight


def p50(values: Sequence[float | None]) -> float | None:
    """Median of non-``None`` values (or ``None`` when empty)."""
    return _percentile(values, 0.5)


def p95(values: Sequence[float | None]) -> float | None:
    """95th percentile of non-``None`` values (or ``None`` when empty)."""
    return _percentile(values, 0.95)
