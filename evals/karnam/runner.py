"""Live and replay evaluation runners for KARNAM.

Both modes share one evaluation path: a :class:`ReplayRecord` is built (from a
live retrieval+generation or from a recorded fixture) and scored through the
Phase 1 ``evaluate_case`` metric.  The live harness indexes each case once per
chunking configuration, retrieves once per case/retrieval configuration, and
caches successful generations; infrastructure failures become ``infra_error``.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING
from typing import Any
from typing import Protocol
from typing import runtime_checkable

from app.application.dtos.internal.analysis_generation import AnalysisGenerationInput
from app.application.dtos.internal.analysis_generation import EvidenceInput
from app.application.dtos.internal.vector_index import IndexedChunk
from app.application.dtos.internal.vector_index import VectorHit
from app.application.exceptions.processing import ProcessingError
from evals.karnam.chunking import ChunkingStrategy
from evals.karnam.chunking import FixedTokenChunker
from evals.karnam.chunking import StructureAwareChunking
from evals.karnam.config import KarnamConfig
from evals.karnam.evaluate import evaluate_case
from evals.karnam.prompts import PROMPT_CURRENT
from evals.karnam.prompts import PROMPT_GROUNDED
from evals.karnam.prompts import build_prompt_b
from evals.karnam.telemetry import CostBreakdown
from evals.karnam.telemetry import Latency
from evals.karnam.telemetry import Pricing
from evals.karnam.telemetry import TokenUsage
from evals.karnam.telemetry import compute_cost
from lexeval.enums import TRANSCRIPT_SOURCE_ID
from lexeval.enums import InfraErrorReason
from lexeval.enums import ResultStatus
from lexeval.results import CaseResult
from lexeval.results import ReplayRecord
from lexeval.results import RetrievalHit

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Sequence

    from app.application.ports.embeddings import EmbeddingPort
    from app.application.ports.tokenization import TokenizerPort
    from app.application.ports.vector_index import VectorIndexPort
    from lexeval.schema import Case
    from lexeval.schema import Dataset


@runtime_checkable
class RawGenerationPort(Protocol):
    """The subset of ``OllamaAnalysisGeneration`` used by the live runner."""

    def build_prompt(self, request: AnalysisGenerationInput) -> str: ...

    async def chat_raw(
        self,
        prompt: str,
        *,
        options: dict[str, Any] | None = None,
    ) -> Any:  # OllamaRawResponse
        ...


@dataclass(frozen=True, slots=True)
class RunConfig:
    """Configuration for one live evaluation run.

    ``temperature=0``, an explicit ``seed`` and ``output_limit`` are applied to
    live generation.  This does not guarantee bitwise reproducibility across
    Ollama builds or hardware, only that we ask for deterministic sampling.
    """

    top_k: int = 10
    score_threshold: float | None = None
    model_name: str = "default"
    embedding_model: str = "nomic-embed-text"
    prompt_id: str = PROMPT_CURRENT
    chunking_id: str = "structure"
    chunk_size_tokens: int = 512
    chunk_overlap_tokens: int = 64
    temperature: float = 0.0
    seed: int = 0
    output_limit: int = 512
    pricing: Pricing | None = None


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """A captured raw generation (before parsing)."""

    prompt: str
    content: str
    usage: TokenUsage


@dataclass(frozen=True, slots=True)
class CaseRunRecord:
    """One evaluated case, with retrieval/generation inputs and telemetry."""

    case_id: str
    language: str
    status: ResultStatus
    infra_reason: InfraErrorReason | None
    model_name: str
    prompt_id: str
    chunking_id: str
    top_k: int
    retrieved: tuple[RetrievalHit, ...]
    prompt: str | None
    raw_output: str | None
    usage: TokenUsage
    latency: Latency
    cost: CostBreakdown
    warmup: bool
    result: CaseResult


@dataclass(frozen=True, slots=True)
class RunManifest:
    """Machine-readable run metadata (Git, dataset, models, settings, versions)."""

    git_sha: str | None
    dataset_hash: str
    dataset_version: str
    model_name: str
    model_digest: str | None
    embedding_model: str
    prompt_id: str
    prompt_version: str
    chunking_id: str
    chunk_size_tokens: int
    chunk_overlap_tokens: int
    top_k: int
    score_threshold: float | None
    temperature: float
    seed: int
    output_limit: int
    pricing: dict[str, float | None]
    dependency_versions: dict[str, str]
    timestamp: str
    mode: str
    limit: int | None
    complete: bool


def corpus_evidence_inputs(hits: Sequence[VectorHit]) -> tuple[EvidenceInput, ...]:
    """Map ranked hits to prompt evidence, excluding the transcript (which is
    already present in the prompt as ``TRANSCRIPT``)."""
    return tuple(
        EvidenceInput(source_id=hit.source_id, quote=hit.text)
        for hit in hits
        if hit.source_id != TRANSCRIPT_SOURCE_ID
    )


def retrieval_hits(hits: Sequence[VectorHit]) -> tuple[RetrievalHit, ...]:
    """Map full vector hits (with chunk_id and score) to Phase 1 retrieval hits."""
    return tuple(
        RetrievalHit(
            chunk_id=hit.chunk_id,
            source_id=hit.source_id,
            quote=hit.text,
            score=hit.score,
        )
        for hit in hits
    )


def select_stratified(cases: Sequence[Case], limit: int | None) -> list[Case]:
    """Return a deterministic stratified subset of *cases* up to *limit*.

    Injection cases are prioritized within each language and languages are
    interleaved, so a small smoke subset always contains both languages and a
    representative *subset* of injection cases.  The dataset has 14 injection
    cases (7 EN / 7 DE); a ``limit=12`` smoke run therefore includes 6 EN and 6
    DE injection cases (12 of 14), never all 14.  ``limit=None`` returns all
    cases in file order.
    """
    ordered = list(cases)
    if limit is None or limit >= len(ordered):
        return ordered

    def _language_key(case: Case) -> tuple[int, str]:
        return (0 if case.injections else 1, case.case_id)

    by_language: dict[str, list[Case]] = {}
    for case in ordered:
        by_language.setdefault(case.language.value, []).append(case)
    for _language, items in by_language.items():
        items.sort(key=_language_key)

    languages = sorted(by_language)
    selected: list[Case] = []
    indexes = {language: 0 for language in languages}
    while len(selected) < limit:
        progressed = False
        for language in languages:
            index = indexes[language]
            if index < len(by_language[language]):
                selected.append(by_language[language][index])
                indexes[language] = index + 1
                progressed = True
                if len(selected) >= limit:
                    break
        if not progressed:
            break
    return selected


class LiveHarness:
    """Runs live cases through indexing -> retrieval -> raw generation -> scoring.

    Caches indexes per (case, chunking), retrieval per (case, chunking,
    retrieval config), and successful generations per (dataset hash, case,
    model, prompt, chunking, retrieval config, generation settings).
    """

    def __init__(
        self,
        *,
        dataset: Dataset,
        config: RunConfig,
        embeddings: EmbeddingPort,
        index_factory: Callable[[str], VectorIndexPort],
        generation_factory: Callable[[str], RawGenerationPort],
        tokenizer: TokenizerPort,
        karnam_config: KarnamConfig | None = None,
    ) -> None:
        self._dataset = dataset
        self._config = config
        self._embeddings = embeddings
        self._index_factory = index_factory
        self._generation_factory = generation_factory
        self._tokenizer = tokenizer
        self._karnam_config = karnam_config or KarnamConfig()

        self._strategies: dict[str, ChunkingStrategy] = {}
        self._indexes: dict[str, VectorIndexPort] = {}
        self._indexed: set[tuple[str, str]] = set()
        self._retrieval_cache: dict[tuple[object, ...], tuple[VectorHit, ...]] = {}
        self._generation_cache: dict[str, GenerationResult] = {}
        self._model_first_call: set[str] = set()

        self.index_calls = 0
        self.search_calls = 0
        self.generation_calls = 0
        self.cache_hits = 0

    # -- chunking / index factories (cached) ---------------------------------

    def _strategy(self, chunking_id: str) -> ChunkingStrategy:
        if chunking_id not in self._strategies:
            if chunking_id == "fixed-token":
                self._strategies[chunking_id] = FixedTokenChunker(
                    self._tokenizer,
                    max_tokens=self._config.chunk_size_tokens,
                    overlap_tokens=self._config.chunk_overlap_tokens,
                )
            else:
                from app.application.services.chunker import Chunker

                self._strategies[chunking_id] = StructureAwareChunking(
                    Chunker(
                        self._tokenizer,
                        max_tokens_per_chunk=self._config.chunk_size_tokens,
                    )
                )
        return self._strategies[chunking_id]

    def _index(self, chunking_id: str) -> VectorIndexPort:
        if chunking_id not in self._indexes:
            self._indexes[chunking_id] = self._index_factory(chunking_id)
        return self._indexes[chunking_id]

    # -- indexing -------------------------------------------------------------

    async def _index_case(self, case: Case, chunking_id: str) -> None:
        key = (case.case_id, chunking_id)
        if key in self._indexed:
            return
        strategy = self._strategy(chunking_id)
        index = self._index(chunking_id)
        sources: list[tuple[str, str]] = [(TRANSCRIPT_SOURCE_ID, case.transcript)]
        sources.extend((document.source_id, document.text) for document in case.corpus)
        for source_id, text in sources:
            chunks = await strategy.chunk(text, source_id)
            if not chunks:
                continue
            vectors = await self._embeddings.embed(tuple(chunk.text for chunk in chunks))
            items = tuple(
                IndexedChunk(
                    chunk_id=f"{case.case_id}:{source_id}:{position}",
                    matter_id=case.case_id,
                    source_id=source_id,
                    text=chunk.text,
                    vector=vector,
                    page_number=chunk.metadata.page_number,
                    position=position,
                )
                for position, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            )
            await index.upsert(items)
        self._indexed.add(key)
        self.index_calls += 1

    # -- retrieval ------------------------------------------------------------

    async def _retrieve(self, case: Case, chunking_id: str) -> tuple[VectorHit, ...]:
        key = (
            case.case_id,
            chunking_id,
            self._config.top_k,
            self._config.score_threshold,
        )
        if key in self._retrieval_cache:
            self.cache_hits += 1
            return self._retrieval_cache[key]
        index = self._index(chunking_id)
        vectors = await self._embeddings.embed((case.transcript,))
        if not vectors:
            hits: tuple[VectorHit, ...] = ()
        else:
            hits = await index.search(
                vectors[0],
                self._config.top_k,
                matter_id=case.case_id,
                score_threshold=self._config.score_threshold,
            )
        self._retrieval_cache[key] = hits
        self.search_calls += 1
        return hits

    # -- generation -----------------------------------------------------------

    def _generation_key(
        self,
        case: Case,
        model: str,
        prompt_id: str,
        chunking_id: str,
    ) -> str:
        payload = [
            self._dataset_hash(),
            case.case_id,
            model,
            prompt_id,
            chunking_id,
            self._config.top_k,
            self._config.score_threshold,
            self._config.temperature,
            self._config.seed,
            self._config.output_limit,
        ]
        return json.dumps(payload, sort_keys=True)

    def _dataset_hash(self) -> str:
        from lexeval.loading import compute_dataset_hash

        return compute_dataset_hash(self._dataset.cases)

    def _build_prompt(
        self,
        request: AnalysisGenerationInput,
        prompt_id: str,
        generation: RawGenerationPort,
    ) -> str:
        if prompt_id == PROMPT_CURRENT:
            return generation.build_prompt(request)
        if prompt_id == PROMPT_GROUNDED:
            return build_prompt_b(request)
        raise ValueError(f"unknown prompt_id: {prompt_id}")

    async def _generate(
        self,
        case: Case,
        hits: tuple[VectorHit, ...],
        model: str,
        prompt_id: str,
        chunking_id: str,
    ) -> tuple[GenerationResult, bool]:
        key = self._generation_key(case, model, prompt_id, chunking_id)
        if key in self._generation_cache:
            self.cache_hits += 1
            return self._generation_cache[key], False

        warmup = model not in self._model_first_call
        self._model_first_call.add(model)

        generation = self._generation_factory(model)
        request = AnalysisGenerationInput(
            analysis_id=uuid.uuid4(),
            meeting_id=uuid.uuid4(),
            transcript=case.transcript,
            evidence=corpus_evidence_inputs(hits),
            analysis_type="full_meeting",
        )
        prompt = self._build_prompt(request, prompt_id, generation)
        options: dict[str, Any] = {
            "temperature": self._config.temperature,
            "seed": self._config.seed,
            "num_predict": self._config.output_limit,
        }
        raw = await generation.chat_raw(prompt, options=options)
        self.generation_calls += 1
        result = GenerationResult(
            prompt=prompt,
            content=raw.content,
            usage=TokenUsage.from_mapping(raw.usage),
        )
        self._generation_cache[key] = result
        return result, warmup

    # -- run ------------------------------------------------------------------

    async def run_case(
        self,
        case: Case,
        *,
        model: str | None = None,
        prompt_id: str | None = None,
        chunking_id: str | None = None,
    ) -> CaseRunRecord:
        model = model or self._config.model_name
        prompt_id = prompt_id or self._config.prompt_id
        chunking_id = chunking_id or self._config.chunking_id

        start = time.perf_counter()
        latency = Latency()
        retrieved: tuple[RetrievalHit, ...] = ()

        try:
            await self._index_case(case, chunking_id)
            t0 = time.perf_counter()
            hits = await self._retrieve(case, chunking_id)
            latency = Latency(retrieval_seconds=time.perf_counter() - t0)
            retrieved = retrieval_hits(hits)
        except ProcessingError as exc:
            return self._infra_record(
                case, model, prompt_id, chunking_id, retrieved,
                InfraErrorReason.RETRIEVAL_DEGRADED, str(exc), latency, False,
            )

        try:
            t0 = time.perf_counter()
            generation, warmup = await self._generate(case, hits, model, prompt_id, chunking_id)
            generation_latency = time.perf_counter() - t0
        except ProcessingError as exc:
            return self._infra_record(
                case, model, prompt_id, chunking_id, retrieved,
                InfraErrorReason.OLLAMA_FAILURE, str(exc),
                Latency(retrieval_seconds=latency.retrieval_seconds), True,
            )

        replay = ReplayRecord(
            case_id=case.case_id,
            status=ResultStatus.OK,
            raw_output=generation.content,
            retrieved=retrieved,
            top_k=self._config.top_k,
        )
        result = evaluate_case(case, replay, self._karnam_config)
        latency = Latency(
            retrieval_seconds=latency.retrieval_seconds,
            generation_seconds=generation_latency,
            end_to_end_seconds=time.perf_counter() - start,
        )
        return CaseRunRecord(
            case_id=case.case_id,
            language=case.language.value,
            status=result.status,
            infra_reason=None,
            model_name=model,
            prompt_id=prompt_id,
            chunking_id=chunking_id,
            top_k=self._config.top_k,
            retrieved=retrieved,
            prompt=generation.prompt,
            raw_output=generation.content,
            usage=generation.usage,
            latency=latency,
            cost=compute_cost(generation.usage, self._config.pricing),
            warmup=warmup,
            result=result,
        )

    def _infra_record(
        self,
        case: Case,
        model: str,
        prompt_id: str,
        chunking_id: str,
        retrieved: tuple[RetrievalHit, ...],
        reason: InfraErrorReason,
        detail: str,
        latency: Latency,
        warmup: bool,
    ) -> CaseRunRecord:
        replay = ReplayRecord(
            case_id=case.case_id,
            status=ResultStatus.INFRA_ERROR,
            infra_reason=reason,
            retrieved=retrieved,
            top_k=self._config.top_k,
        )
        result = evaluate_case(case, replay, self._karnam_config)
        return CaseRunRecord(
            case_id=case.case_id,
            language=case.language.value,
            status=ResultStatus.INFRA_ERROR,
            infra_reason=reason,
            model_name=model,
            prompt_id=prompt_id,
            chunking_id=chunking_id,
            top_k=self._config.top_k,
            retrieved=retrieved,
            prompt=None,
            raw_output=None,
            usage=TokenUsage(),
            latency=latency,
            cost=CostBreakdown(),
            warmup=warmup,
            result=result,
        )
