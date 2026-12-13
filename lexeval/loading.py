"""Deterministic dataset loading and hashing.

Loading is stable: cases are returned in file order, records are parsed by the
strict schema, and the dataset hash is computed over the canonical serialized
content (key-sorted JSON) so it is independent of line endings and formatting.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

from lexeval.enums import InfraErrorReason
from lexeval.enums import ResultStatus
from lexeval.results import ReplayRecord
from lexeval.results import RetrievalHit
from lexeval.schema import Dataset
from lexeval.schema import DatasetSchemaError
from lexeval.schema import canonical_case_json
from lexeval.schema import case_from_dict

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lexeval.schema import Case


def parse_jsonl(text: str) -> list[dict]:
    """Parse newline-delimited JSON, ignoring blank lines.

    Raises :class:`DatasetSchemaError` if a line is not valid JSON.
    """
    records: list[dict] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DatasetSchemaError(f"line {line_no}: invalid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise DatasetSchemaError(f"line {line_no}: record must be an object")
        records.append(value)
    return records


def cases_from_records(records: Sequence[dict]) -> tuple[Case, ...]:
    """Parse JSONL records into ordered cases (strict)."""
    return tuple(case_from_dict(record) for record in records)


def load_dataset(path: str | Path) -> Dataset:
    """Load a versioned dataset JSONL file into an ordered :class:`Dataset`.

    The version string is taken from the file stem's last component, e.g.
    ``karnam_v1.jsonl`` -> ``v1``.
    """
    file_path = Path(path)
    version = file_path.stem.rsplit("_", maxsplit=1)[-1] or "unknown"
    cases = cases_from_records(parse_jsonl(file_path.read_text(encoding="utf-8")))
    return Dataset(version=version, cases=cases)


def compute_dataset_hash(cases: Sequence[Case]) -> str:
    """Return the SHA-256 of the canonical serialization of *cases*."""
    payload = "\n".join(canonical_case_json(case) for case in cases)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_dataset_hash_from_file(path: str | Path) -> str:
    """Load *path* and return its deterministic content hash."""
    return compute_dataset_hash(load_dataset(path).cases)


def replay_from_dict(raw: dict) -> ReplayRecord:
    """Parse one replay record (strict-ish; raises on unknown status values)."""
    if not isinstance(raw, dict):
        raise DatasetSchemaError("replay record must be an object")
    case_id = raw.get("case_id", "")
    if not isinstance(case_id, str) or not case_id.strip():
        raise DatasetSchemaError("replay record: 'case_id' must be a non-empty string")
    status = ResultStatus(raw.get("status", "ok"))
    infra_raw = raw.get("infra_reason")
    infra_reason = InfraErrorReason(infra_raw) if infra_raw is not None else None
    raw_output = raw.get("raw_output")
    if raw_output is not None and not isinstance(raw_output, str):
        raise DatasetSchemaError("replay record: 'raw_output' must be a string or null")
    top_k = int(raw.get("top_k", 10))
    retrieved_raw = raw.get("retrieved", [])
    if not isinstance(retrieved_raw, list):
        raise DatasetSchemaError("replay record: 'retrieved' must be a list")
    retrieved = tuple(
        RetrievalHit(
            chunk_id=str(hit.get("chunk_id", "")),
            source_id=str(hit.get("source_id", "")),
            quote=str(hit.get("quote", "")),
            score=float(hit.get("score", 0.0)),
        )
        for hit in retrieved_raw
    )
    return ReplayRecord(
        case_id=case_id,
        status=status,
        infra_reason=infra_reason,
        raw_output=raw_output,
        retrieved=retrieved,
        top_k=top_k,
    )


def load_replays(path: str | Path) -> tuple[ReplayRecord, ...]:
    """Load replay records from a JSONL file in file order."""
    records = parse_jsonl(Path(path).read_text(encoding="utf-8"))
    return tuple(replay_from_dict(record) for record in records)
