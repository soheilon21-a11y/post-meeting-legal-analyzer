"""Fixed-token chunking (chunking B) tests: boundaries, overlap, oversized."""

from __future__ import annotations

import pytest

from app.infrastructure.ai.tokenizers.simple_tokenizer import SimpleTokenizer
from evals.karnam.chunking import FixedTokenChunker
from evals.karnam.chunking import split_sentences


def test_split_sentences_keeps_punctuation() -> None:
    assert split_sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]


def test_split_sentences_empty() -> None:
    assert split_sentences("   ") == []


async def test_fixed_chunk_boundaries_no_overlap() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=5, overlap_tokens=0)
    chunks = await chunker.chunk("a b. c d. e f. g h.", "doc")
    assert [chunk.text for chunk in chunks] == ["a b. c d.", "e f. g h."]


async def test_fixed_chunk_overlap_carries_tail_sentence() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=4, overlap_tokens=2)
    chunks = await chunker.chunk("a b. c d. e f. g h.", "doc")
    assert [chunk.text for chunk in chunks] == ["a b. c d.", "c d. e f.", "e f. g h."]


async def test_oversized_sentence_is_preserved_alone() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=3, overlap_tokens=0)
    chunks = await chunker.chunk("a b. c d e f g h. i j.", "doc")
    assert [chunk.text for chunk in chunks] == ["a b.", "c d e f g h.", "i j."]


async def test_no_loop_when_overlap_swallows_sentence() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=6, overlap_tokens=5)
    chunks = await chunker.chunk("a b c d. e f g h.", "doc")
    assert len(chunks) == 2
    assert [chunk.text for chunk in chunks] == ["a b c d.", "e f g h."]


async def test_empty_text_yields_no_chunks() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=5)
    assert await chunker.chunk("", "doc") == []


def test_overlap_must_be_less_than_max_tokens() -> None:
    with pytest.raises(ValueError):
        FixedTokenChunker(SimpleTokenizer(), max_tokens=5, overlap_tokens=5)
    with pytest.raises(ValueError):
        FixedTokenChunker(SimpleTokenizer(), max_tokens=5, overlap_tokens=6)


def test_max_tokens_must_be_positive() -> None:
    with pytest.raises(ValueError):
        FixedTokenChunker(SimpleTokenizer(), max_tokens=0)


async def test_chunk_metadata_preserves_source_id() -> None:
    chunker = FixedTokenChunker(SimpleTokenizer(), max_tokens=10)
    chunks = await chunker.chunk("hello world.", "contract-1")
    assert chunks[0].metadata.source_id == "contract-1"
    assert chunks[0].metadata.source_type == "document"
