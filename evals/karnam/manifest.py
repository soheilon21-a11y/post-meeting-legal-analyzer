"""Run manifest construction: Git SHA, dataset hash, versions and settings."""

from __future__ import annotations

import subprocess
from datetime import UTC
from datetime import datetime
from importlib import metadata
from typing import TYPE_CHECKING

from evals.karnam.runner import RunManifest
from evals.karnam.telemetry import Pricing

if TYPE_CHECKING:
    from evals.karnam.runner import RunConfig
    from lexeval.schema import Dataset

_PACKAGES = ("pydantic", "ollama", "qdrant-client", "pytest")


def git_sha() -> str | None:
    """Return the current commit SHA, or ``None`` when git is unavailable."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for package in _PACKAGES:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = "unknown"
    return versions


def config_signature(manifest: RunManifest) -> str:
    """Return a stable hash of the quality-relevant run configuration.

    Two runs with the same signature are comparable under the same baseline.
    """
    import hashlib
    import json

    fields = {
        "mode": manifest.mode,
        "model_name": manifest.model_name,
        "prompt_id": manifest.prompt_id,
        "chunking_id": manifest.chunking_id,
        "chunk_size_tokens": manifest.chunk_size_tokens,
        "chunk_overlap_tokens": manifest.chunk_overlap_tokens,
        "top_k": manifest.top_k,
        "score_threshold": manifest.score_threshold,
        "temperature": manifest.temperature,
        "seed": manifest.seed,
        "output_limit": manifest.output_limit,
    }
    payload = json.dumps(fields, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_manifest(
    *,
    dataset: Dataset,
    config: RunConfig,
    mode: str,
    limit: int | None,
    complete: bool,
    model_digest: str | None = None,
) -> RunManifest:
    from lexeval.loading import compute_dataset_hash

    pricing = config.pricing or Pricing()
    return RunManifest(
        git_sha=git_sha(),
        dataset_hash=compute_dataset_hash(dataset.cases),
        dataset_version=dataset.version,
        model_name=config.model_name,
        model_digest=model_digest,
        embedding_model=config.embedding_model,
        prompt_id=config.prompt_id,
        prompt_version="current" if config.prompt_id == "current" else config.prompt_id,
        chunking_id=config.chunking_id,
        chunk_size_tokens=config.chunk_size_tokens,
        chunk_overlap_tokens=config.chunk_overlap_tokens,
        top_k=config.top_k,
        score_threshold=config.score_threshold,
        temperature=config.temperature,
        seed=config.seed,
        output_limit=config.output_limit,
        pricing={
            "input_per_1k": pricing.input_per_1k,
            "output_per_1k": pricing.output_per_1k,
        },
        dependency_versions=dependency_versions(),
        timestamp=datetime.now(UTC).isoformat(),
        mode=mode,
        limit=limit,
        complete=complete,
    )
