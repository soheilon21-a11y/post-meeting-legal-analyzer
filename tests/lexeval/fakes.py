"""Offline fakes for LexEval runner tests (no Ollama, no server Qdrant)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from app.application.dtos.internal.vector_index import VectorHit
from app.application.exceptions.processing import ProcessingError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from app.application.dtos.internal.vector_index import IndexedChunk


class FakeEmbeddings:
    """Deterministic fake embeddings (fixed small vectors)."""

    def __init__(self, dimension: int = 2) -> None:
        self._dimension = dimension
        self.calls: list[tuple[str, ...]] = []

    async def embed(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        self.calls.append(tuple(texts))
        return tuple(tuple(float(i % self._dimension) for i in range(self._dimension)) for _ in texts)


class FakeIndex:
    """In-memory vector index returning preconfigured hits."""

    def __init__(
        self,
        *,
        hits: Sequence[VectorHit] = (),
        raise_on_search: str | None = None,
        raise_on_upsert: str | None = None,
    ) -> None:
        self.upserted: list[IndexedChunk] = []
        self.search_calls: list[dict[str, object]] = []
        self._hits = tuple(hits)
        self._raise_on_search = raise_on_search
        self._raise_on_upsert = raise_on_upsert

    async def upsert(self, items: Sequence[IndexedChunk]) -> None:
        if self._raise_on_upsert:
            raise ProcessingError("vector_index_upsert", self._raise_on_upsert)
        self.upserted.extend(items)

    async def search(
        self,
        vector: Sequence[float],
        limit: int,
        *,
        matter_id: str | None = None,
        score_threshold: float | None = None,
    ) -> tuple[VectorHit, ...]:
        self.search_calls.append(
            {"limit": limit, "matter_id": matter_id, "score_threshold": score_threshold}
        )
        if self._raise_on_search:
            raise ProcessingError("vector_index_search", self._raise_on_search)
        return self._hits[:limit]

    async def scroll_by_matter(self, matter_id: str) -> tuple[VectorHit, ...]:
        return ()


class FakeGeneration:
    """Fake raw generation adapter (build_prompt + chat_raw)."""

    def __init__(
        self,
        *,
        content: str = '{"summary": "s", "risks": [], "obligations": [], "action_items": []}',
        usage: dict[str, int | float] | None = None,
        prompt: str = "PROMPT",
        raise_error: str | None = None,
    ) -> None:
        self._content = content
        self._usage = dict(usage or {})
        self._prompt = prompt
        self._raise_error = raise_error
        self.calls: list[dict[str, object]] = []

    def build_prompt(self, request: object) -> str:
        return self._prompt

    async def chat_raw(
        self,
        prompt: str,
        *,
        options: dict[str, object] | None = None,
    ) -> SimpleNamespace:
        self.calls.append({"prompt": prompt, "options": options})
        if self._raise_error:
            raise ProcessingError("analysis_generation", self._raise_error)
        return SimpleNamespace(content=self._content, usage=self._usage)


class FakeOllamaClient:
    """Deterministic fake Ollama client for ``chat_raw`` tests."""

    def __init__(
        self,
        content: str,
        *,
        usage: dict[str, int | float] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._content = content
        self._usage = dict(usage or {})
        self._error = error
        self.calls: list[dict[str, object]] = []

    def chat(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        response: dict[str, object] = {"message": {"content": self._content}}
        response.update(self._usage)
        return response
