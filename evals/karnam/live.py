"""Live adapter wiring: isolated Qdrant collections and a harness factory.

The isolated index factory never touches existing application collections or
data: it creates a fresh collection (or fresh local path) per chunking
configuration and cleans up afterwards.
"""

from __future__ import annotations

import contextlib
import shutil
import uuid
from typing import TYPE_CHECKING

from app.infrastructure.retrieval.qdrant_vector_index import QdrantVectorIndex
from evals.karnam.runner import LiveHarness
from evals.karnam.runner import RunConfig

if TYPE_CHECKING:
    from pathlib import Path

    from app.application.ports.embeddings import EmbeddingPort
    from app.application.ports.tokenization import TokenizerPort
    from app.application.ports.vector_index import VectorIndexPort
    from evals.karnam.config import KarnamConfig
    from lexeval.schema import Dataset


class IsolatedQdrantIndexFactory:
    """Creates isolated ``QdrantVectorIndex`` instances and cleans them up."""

    def __init__(
        self,
        *,
        dimension: int,
        local_path: Path | None = None,
        host: str = "localhost",
        port: int = 6333,
    ) -> None:
        self._dimension = dimension
        self._local_path = local_path
        self._host = host
        self._port = port
        self._collections: list[tuple[object, str]] = []
        self._temp_dirs: list[Path] = []

    def create(self, chunking_id: str) -> VectorIndexPort:
        from qdrant_client import QdrantClient

        suffix = uuid.uuid4().hex[:8]
        collection = f"lexeval_{chunking_id}_{suffix}"
        if self._local_path is not None:
            directory = self._local_path / f"lexeval-{chunking_id}-{suffix}"
            directory.mkdir(parents=True, exist_ok=True)
            self._temp_dirs.append(directory)
            client = QdrantClient(path=str(directory))
        else:
            client = QdrantClient(host=self._host, port=self._port)
        self._collections.append((client, collection))
        return QdrantVectorIndex(
            collection_name=collection,
            dimension=self._dimension,
            client=client,
        )

    def cleanup(self) -> None:
        for client, collection in self._collections:
            with contextlib.suppress(Exception):
                client.delete_collection(collection)
            close = getattr(client, "close", None)
            if callable(close):
                with contextlib.suppress(Exception):
                    close()
        self._collections.clear()
        for directory in self._temp_dirs:
            shutil.rmtree(directory, ignore_errors=True)
        self._temp_dirs.clear()


def build_live_harness(
    *,
    dataset: Dataset,
    config: RunConfig,
    embeddings: EmbeddingPort,
    index_factory: object,
    generation_factory: object,
    tokenizer: TokenizerPort,
    karnam_config: KarnamConfig | None = None,
) -> LiveHarness:
    return LiveHarness(
        dataset=dataset,
        config=config,
        embeddings=embeddings,
        index_factory=index_factory,
        generation_factory=generation_factory,
        tokenizer=tokenizer,
        karnam_config=karnam_config,
    )
