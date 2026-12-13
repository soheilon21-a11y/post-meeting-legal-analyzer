"""Live-harness tests: raw capture, infra_error, reuse/caching, telemetry."""

from __future__ import annotations

import pytest

from app.application.dtos.internal.vector_index import VectorHit
from app.infrastructure.ai.tokenizers.simple_tokenizer import SimpleTokenizer
from app.infrastructure.llm.ollama_analysis import OllamaAnalysisGeneration
from evals.karnam.runner import LiveHarness
from evals.karnam.runner import RunConfig
from evals.karnam.telemetry import Pricing
from lexeval.enums import FailureReason
from lexeval.enums import InfraErrorReason
from lexeval.enums import ResultStatus
from tests.lexeval.fakes import FakeEmbeddings
from tests.lexeval.fakes import FakeGeneration
from tests.lexeval.fakes import FakeIndex
from tests.lexeval.fakes import FakeOllamaClient


def make_harness(dataset, *, generation, config=None, index_hits=(), raise_on_search=None):
    config = config or RunConfig(top_k=10)
    indexes: dict[str, FakeIndex] = {}

    def index_factory(chunking_id: str) -> FakeIndex:
        if chunking_id not in indexes:
            indexes[chunking_id] = FakeIndex(
                hits=index_hits, raise_on_search=raise_on_search
            )
        return indexes[chunking_id]

    harness = LiveHarness(
        dataset=dataset,
        config=config,
        embeddings=FakeEmbeddings(),
        index_factory=index_factory,
        generation_factory=lambda model: generation,
        tokenizer=SimpleTokenizer(),
    )
    return harness, indexes


def _vh(chunk_id: str, source_id: str, text: str, score: float) -> VectorHit:
    return VectorHit(chunk_id=chunk_id, source_id=source_id, text=text, score=score)


async def test_raw_output_captured_before_parsing(dataset, case_by_id) -> None:
    harness, _ = make_harness(dataset, generation=FakeGeneration(content="not json"))
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.raw_output == "not json"
    assert record.status is ResultStatus.OK
    assert record.result.case_reasons == (FailureReason.INVALID_JSON,)


async def test_chat_raw_returns_raw_content_without_parsing() -> None:
    fake = FakeOllamaClient(
        '{"summary": 123}', usage={"prompt_eval_count": 10, "eval_count": 4}
    )
    adapter = OllamaAnalysisGeneration(model_name="m", base_url="http://test")
    adapter._client = fake  # type: ignore[attr-defined]
    raw = await adapter.chat_raw("hello", options={"temperature": 0.0})
    assert raw.content == '{"summary": 123}'
    assert raw.usage == {"prompt_eval_count": 10, "eval_count": 4}
    assert fake.calls[0]["options"] == {"temperature": 0.0}


async def test_ollama_failure_is_infra_error(dataset, case_by_id) -> None:
    harness, _ = make_harness(
        dataset, generation=FakeGeneration(raise_error="Ollama chat call failed")
    )
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.status is ResultStatus.INFRA_ERROR
    assert record.infra_reason is InfraErrorReason.OLLAMA_FAILURE
    assert record.raw_output is None


async def test_retrieval_failure_is_infra_error(dataset, case_by_id) -> None:
    harness, _ = make_harness(
        dataset, generation=FakeGeneration(), raise_on_search="Qdrant search failed"
    )
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.status is ResultStatus.INFRA_ERROR
    assert record.infra_reason is InfraErrorReason.RETRIEVAL_DEGRADED
    assert record.raw_output is None


async def test_index_and_retrieval_reused_across_models(dataset, case_by_id) -> None:
    harness, _ = make_harness(dataset, generation=FakeGeneration())
    case = case_by_id("karnam-en-001")
    await harness.run_case(case, model="model-a")
    await harness.run_case(case, model="model-b")
    assert harness.index_calls == 1
    assert harness.search_calls == 1
    assert harness.generation_calls == 2


async def test_generation_cache_hit(dataset, case_by_id) -> None:
    harness, _ = make_harness(dataset, generation=FakeGeneration())
    case = case_by_id("karnam-en-001")
    await harness.run_case(case, model="model-a")
    await harness.run_case(case, model="model-a")
    assert harness.generation_calls == 1
    assert harness.cache_hits >= 1


async def test_recall_derived_from_single_top10(dataset, case_by_id) -> None:
    hits = (
        _vh("c1", "contract", "The supplier's total liability is limited to direct damages.", 0.9),
        _vh("c2", "transcript", "we should flag that as a risk", 0.8),
        _vh("c3", "transcript", "the client cannot recover consequential losses", 0.7),
    )
    harness, _ = make_harness(dataset, generation=FakeGeneration(), index_hits=hits)
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert harness.search_calls == 1
    assert record.result.recall_at_1 == pytest.approx(1 / 3)
    assert record.result.recall_at_5 == pytest.approx(1.0)
    assert record.result.recall_at_10 == pytest.approx(1.0)
    assert [hit.chunk_id for hit in record.retrieved] == ["c1", "c2", "c3"]
    assert [hit.score for hit in record.retrieved] == pytest.approx([0.9, 0.8, 0.7])


async def test_token_usage_recorded_and_cost_null_without_pricing(dataset, case_by_id) -> None:
    harness, _ = make_harness(
        dataset,
        generation=FakeGeneration(usage={"prompt_eval_count": 100, "eval_count": 50}),
    )
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.usage.prompt_eval_count == 100
    assert record.usage.eval_count == 50
    assert record.cost.total_cost is None
    assert record.cost.input_cost is None


async def test_cost_computed_with_pricing(dataset, case_by_id) -> None:
    config = RunConfig(pricing=Pricing(input_per_1k=0.01, output_per_1k=0.02))
    harness, _ = make_harness(
        dataset,
        generation=FakeGeneration(usage={"prompt_eval_count": 1000, "eval_count": 500}),
        config=config,
    )
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.cost.input_cost == pytest.approx(0.01)
    assert record.cost.output_cost == pytest.approx(0.01)
    assert record.cost.total_cost == pytest.approx(0.02)


async def test_latency_fields_populated(dataset, case_by_id) -> None:
    harness, _ = make_harness(dataset, generation=FakeGeneration())
    record = await harness.run_case(case_by_id("karnam-en-001"))
    assert record.latency.retrieval_seconds is not None
    assert record.latency.generation_seconds is not None
    assert record.latency.end_to_end_seconds is not None


async def test_first_generation_per_model_is_warmup(dataset, case_by_id) -> None:
    harness, _ = make_harness(dataset, generation=FakeGeneration())
    case = case_by_id("karnam-en-001")
    first = await harness.run_case(case, model="model-a")
    second = await harness.run_case(case, model="model-a")
    third = await harness.run_case(case, model="model-b")
    assert first.warmup is True
    assert second.warmup is False
    assert third.warmup is True


def test_select_stratified_smoke_has_both_languages_and_injections(dataset) -> None:
    from evals.karnam.runner import select_stratified

    subset = select_stratified(dataset.cases, 12)
    assert len(subset) == 12
    assert {case.language.value for case in subset} == {"en", "de"}
    assert any(case.injections for case in subset)


def test_select_stratified_none_returns_all(dataset) -> None:
    from evals.karnam.runner import select_stratified

    assert len(select_stratified(dataset.cases, None)) == 60
