"""Qdrant isolation and cleanup tests (embedded local storage, offline)."""

from __future__ import annotations

from app.application.dtos.internal.vector_index import IndexedChunk
from evals.karnam.live import IsolatedQdrantIndexFactory


def _chunk(chunk_id: str, matter_id: str, text: str) -> IndexedChunk:
    return IndexedChunk(
        chunk_id=chunk_id,
        matter_id=matter_id,
        source_id="doc-1",
        text=text,
        vector=(1.0, 0.0, 0.0, 0.0),
        position=0,
    )


async def test_isolated_collections_do_not_share_data(tmp_path) -> None:
    factory = IsolatedQdrantIndexFactory(dimension=4, local_path=tmp_path / "qdrant")
    index_a = factory.create("structure")
    index_b = factory.create("fixed-token")

    await index_a.upsert([_chunk("c1", "m", "hello world")])
    hits_a = await index_a.search((1.0, 0.0, 0.0, 0.0), limit=5, matter_id="m")
    hits_b = await index_b.search((1.0, 0.0, 0.0, 0.0), limit=5, matter_id="m")

    assert len(hits_a) == 1
    assert len(hits_b) == 0

    factory.cleanup()


async def test_factory_tracks_and_clears_internal_state(tmp_path) -> None:
    factory = IsolatedQdrantIndexFactory(dimension=4, local_path=tmp_path / "qdrant")
    factory.create("structure")
    factory.create("fixed-token")
    assert len(factory._collections) == 2
    assert len(factory._temp_dirs) == 2

    factory.cleanup()
    assert factory._collections == []
    assert factory._temp_dirs == []


async def test_collection_names_are_isolated_and_prefixed(tmp_path) -> None:
    factory = IsolatedQdrantIndexFactory(dimension=4, local_path=tmp_path / "qdrant")
    index = factory.create("structure")
    assert index._collection_name.startswith("lexeval_structure_")
    factory.cleanup()
