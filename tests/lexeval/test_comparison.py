"""One-factor comparison tests: call counts and no fabricated full matrix."""

from __future__ import annotations

from app.infrastructure.ai.tokenizers.simple_tokenizer import SimpleTokenizer
from evals.karnam.comparison import ComparisonConfig
from evals.karnam.comparison import ComparisonRunner
from evals.karnam.runner import LiveHarness
from evals.karnam.runner import RunConfig
from tests.lexeval.fakes import FakeEmbeddings
from tests.lexeval.fakes import FakeGeneration
from tests.lexeval.fakes import FakeIndex


def _make_harness(dataset) -> LiveHarness:
    indexes: dict[str, FakeIndex] = {}

    def index_factory(chunking_id: str) -> FakeIndex:
        if chunking_id not in indexes:
            indexes[chunking_id] = FakeIndex(hits=())
        return indexes[chunking_id]

    return LiveHarness(
        dataset=dataset,
        config=RunConfig(),
        embeddings=FakeEmbeddings(),
        index_factory=index_factory,
        generation_factory=lambda model: FakeGeneration(),
        tokenizer=SimpleTokenizer(),
    )


async def test_one_factor_comparison_call_counts(dataset, case_by_id) -> None:
    harness = _make_harness(dataset)
    runner = ComparisonRunner(
        harness, ComparisonConfig(baseline_model="model-a", model_b="model-b")
    )
    result = await runner.run([case_by_id("karnam-en-001")])

    # 1 case x 2 chunkings indexed, 2 retrievals (one per chunking), 4 generations.
    assert harness.index_calls == 2
    assert harness.search_calls == 2
    assert harness.generation_calls == 4

    assert set(result.arms) == {"baseline", "model_b", "prompt_b", "chunking_b"}
    assert len(result.baseline) == 1
    assert len(result.model_b) == 1
    assert len(result.prompt_b) == 1
    assert len(result.chunking_b) == 1


async def test_comparison_has_no_full_matrix_arms(dataset, case_by_id) -> None:
    harness = _make_harness(dataset)
    result = await ComparisonRunner(
        harness, ComparisonConfig(baseline_model="a", model_b="b")
    ).run([case_by_id("karnam-en-001")])
    # One-factor design only: baseline + the three single-factor variants.
    assert sorted(result.arms) == ["baseline", "chunking_b", "model_b", "prompt_b"]
    # No interaction arms (e.g. model_b x prompt_b) are ever materialized.
    assert not hasattr(result, "model_b_prompt_b")
