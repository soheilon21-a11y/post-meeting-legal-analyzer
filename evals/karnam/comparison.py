"""One-factor-at-a-time comparisons with a shared baseline.

The default comparison is baseline versus model B, baseline versus prompt B,
and baseline versus chunking B, each reusing the same baseline.  This is a
one-factor design; interaction effects are never claimed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from evals.karnam.prompts import PROMPT_CURRENT
from evals.karnam.prompts import PROMPT_GROUNDED

if TYPE_CHECKING:
    from collections.abc import Sequence

    from evals.karnam.runner import CaseRunRecord
    from evals.karnam.runner import LiveHarness
    from lexeval.schema import Case


@dataclass(frozen=True, slots=True)
class ComparisonConfig:
    """Identities of the factors under test (already-installed models only)."""

    baseline_model: str
    model_b: str
    baseline_prompt: str = PROMPT_CURRENT
    prompt_b: str = PROMPT_GROUNDED
    baseline_chunking: str = "structure"
    chunking_b: str = "fixed-token"


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    """Records for each arm.  Arms share the same ordered case list."""

    config: ComparisonConfig
    baseline: tuple[CaseRunRecord, ...]
    model_b: tuple[CaseRunRecord, ...]
    prompt_b: tuple[CaseRunRecord, ...]
    chunking_b: tuple[CaseRunRecord, ...]

    @property
    def arms(self) -> dict[str, tuple[CaseRunRecord, ...]]:
        return {
            "baseline": self.baseline,
            "model_b": self.model_b,
            "prompt_b": self.prompt_b,
            "chunking_b": self.chunking_b,
        }


class ComparisonRunner:
    """Runs the shared baseline plus the three one-factor variants."""

    def __init__(self, harness: LiveHarness, config: ComparisonConfig) -> None:
        self._harness = harness
        self._config = config

    async def run(self, cases: Sequence[Case]) -> ComparisonResult:
        baseline = await self._collect(
            cases,
            model=self._config.baseline_model,
            prompt_id=self._config.baseline_prompt,
            chunking_id=self._config.baseline_chunking,
        )
        model_b = await self._collect(
            cases,
            model=self._config.model_b,
            prompt_id=self._config.baseline_prompt,
            chunking_id=self._config.baseline_chunking,
        )
        prompt_b = await self._collect(
            cases,
            model=self._config.baseline_model,
            prompt_id=self._config.prompt_b,
            chunking_id=self._config.baseline_chunking,
        )
        chunking_b = await self._collect(
            cases,
            model=self._config.baseline_model,
            prompt_id=self._config.baseline_prompt,
            chunking_id=self._config.chunking_b,
        )
        return ComparisonResult(
            config=self._config,
            baseline=baseline,
            model_b=model_b,
            prompt_b=prompt_b,
            chunking_b=chunking_b,
        )

    async def _collect(
        self,
        cases: Sequence[Case],
        *,
        model: str,
        prompt_id: str,
        chunking_id: str,
    ) -> tuple[CaseRunRecord, ...]:
        records: list[CaseRunRecord] = []
        for case in cases:
            records.append(
                await self._harness.run_case(
                    case,
                    model=model,
                    prompt_id=prompt_id,
                    chunking_id=chunking_id,
                )
            )
        return tuple(records)
