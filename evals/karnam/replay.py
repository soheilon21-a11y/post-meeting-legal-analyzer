"""Replay runner: evaluate recorded raw-output fixtures through the same path.

Replay runs have no live telemetry (no latency/token usage), so those fields
are left empty and cost is ``None``.  They are otherwise identical to live
records.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from evals.karnam.evaluate import evaluate_case
from evals.karnam.runner import CaseRunRecord
from evals.karnam.telemetry import CostBreakdown
from evals.karnam.telemetry import Latency
from evals.karnam.telemetry import TokenUsage

if TYPE_CHECKING:
    from evals.karnam.config import KarnamConfig
    from lexeval.results import ReplayRecord
    from lexeval.schema import Dataset


def run_replay(
    dataset: Dataset,
    replays: tuple[ReplayRecord, ...],
    config: KarnamConfig,
) -> tuple[CaseRunRecord, ...]:
    """Evaluate recorded replays against the golden dataset."""
    by_id = {case.case_id: case for case in dataset.cases}
    records: list[CaseRunRecord] = []
    for replay in replays:
        case = by_id[replay.case_id]
        result = evaluate_case(case, replay, config)
        records.append(
            CaseRunRecord(
                case_id=case.case_id,
                language=case.language.value,
                status=result.status,
                infra_reason=result.infra_reason,
                model_name="",
                prompt_id="",
                chunking_id="",
                top_k=replay.top_k,
                retrieved=replay.retrieved,
                prompt=None,
                raw_output=replay.raw_output,
                usage=TokenUsage(),
                latency=Latency(),
                cost=CostBreakdown(),
                warmup=False,
                result=result,
            )
        )
    return tuple(records)
