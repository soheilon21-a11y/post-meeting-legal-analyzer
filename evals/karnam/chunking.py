"""Chunking strategies for KARNAM corpus indexing.

Chunking A is the current production structure-aware ``Chunker``.  Chunking B
is a deterministic fixed-token chunker with configurable sentence-boundary
overlap that keeps oversized sentences intact and cannot loop.
"""

from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING
from typing import Protocol
from typing import runtime_checkable

from app.domain.chunking.value_objects import Chunk
from app.domain.chunking.value_objects import ChunkMetadata
from app.domain.document.entities import DocumentSegment
from app.domain.document.value_objects import ContentHash

if TYPE_CHECKING:
    from app.application.ports.tokenization import TokenizerPort
    from app.application.services.chunker import Chunker

_SENTENCE_END = re.compile(r"[.!?]\s*")


def split_sentences(text: str) -> list[str]:
    """Split *text* into sentences at ``.``/``!``/``?``, keeping punctuation."""
    stripped = text.strip()
    if not stripped:
        return []
    sentences: list[str] = []
    start = 0
    for match in _SENTENCE_END.finditer(stripped):
        sentences.append(stripped[start : match.end()])
        start = match.end()
    if start < len(stripped):
        sentences.append(stripped[start:])
    return [sentence.strip() for sentence in sentences if sentence.strip()]


@runtime_checkable
class ChunkingStrategy(Protocol):
    """A strategy that turns raw text into production ``Chunk`` objects."""

    name: str

    async def chunk(
        self,
        text: str,
        source_id: str,
        *,
        page_number: int | None = None,
    ) -> list[Chunk]: ...


class StructureAwareChunking:
    """Chunking A: the current production structure-aware ``Chunker``."""

    name = "structure"

    def __init__(self, chunker: Chunker) -> None:
        self._chunker = chunker

    async def chunk(
        self,
        text: str,
        source_id: str,
        *,
        page_number: int | None = None,
    ) -> list[Chunk]:
        segments = [
            DocumentSegment(
                text=paragraph,
                content_hash=ContentHash(
                    hashlib.sha256(paragraph.encode("utf-8")).hexdigest()
                ),
                paragraph_number=position,
            )
            for position, paragraph in enumerate(
                (p.strip() for p in text.split("\n\n") if p.strip()), start=1
            )
        ]
        if not segments:
            return []
        return await self._chunker.chunk_document(segments, source_id)


class FixedTokenChunker:
    """Chunking B: deterministic fixed-token chunking with configurable overlap.

    Sentences are atomic.  Chunks accumulate sentences up to ``max_tokens``;
    when a chunk overflows, a new chunk starts with the trailing sentences of
    the previous chunk that fit within ``overlap_tokens`` (never the whole
    chunk, so progress is guaranteed).  A sentence larger than ``max_tokens``
    is preserved as a single oversized chunk.
    """

    name = "fixed-token"

    def __init__(
        self,
        tokenizer: TokenizerPort,
        *,
        max_tokens: int,
        overlap_tokens: int = 0,
    ) -> None:
        if max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if overlap_tokens < 0:
            raise ValueError("overlap_tokens must be >= 0")
        if overlap_tokens >= max_tokens:
            raise ValueError("overlap_tokens must be < max_tokens")
        self._tokenizer = tokenizer
        self._max_tokens = max_tokens
        self._overlap_tokens = overlap_tokens

    async def chunk(
        self,
        text: str,
        source_id: str,
        *,
        page_number: int | None = None,
    ) -> list[Chunk]:
        sentences = split_sentences(text)
        if not sentences:
            return []

        groups: list[list[str]] = []
        current: list[str] = []
        current_tokens = 0
        for sentence in sentences:
            sentence_tokens = (await self._tokenizer.count(sentence)).value
            if sentence_tokens > self._max_tokens:
                if current:
                    groups.append(current)
                    current = []
                    current_tokens = 0
                groups.append([sentence])
                continue
            if current and current_tokens + sentence_tokens > self._max_tokens:
                groups.append(current)
                current, current_tokens = await self._overlap_tail(current)
            current.append(sentence)
            current_tokens += sentence_tokens
        if current:
            groups.append(current)

        return [
            Chunk(
                text=" ".join(group),
                metadata=ChunkMetadata(
                    source_type="document",
                    source_id=source_id,
                    page_number=page_number,
                ),
            )
            for group in groups
        ]

    async def _overlap_tail(self, sentences: list[str]) -> tuple[list[str], int]:
        if self._overlap_tokens <= 0 or len(sentences) <= 1:
            return [], 0
        tail: list[str] = []
        tokens = 0
        # Never carry the whole chunk (exclude the first sentence) so the next
        # chunk always makes progress.
        for sentence in reversed(sentences[1:]):
            count = (await self._tokenizer.count(sentence)).value
            if tokens + count > self._overlap_tokens:
                break
            tail.append(sentence)
            tokens += count
        tail.reverse()
        return tail, tokens
