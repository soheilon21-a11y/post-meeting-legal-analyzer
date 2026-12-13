"""KARNAM golden dataset validation and loading tests."""

from __future__ import annotations

import json

import pytest

from evals.karnam.config import DATA_DIR
from lexeval.enums import ClaimKind
from lexeval.enums import ClaimLabel
from lexeval.loading import compute_dataset_hash
from lexeval.loading import load_dataset
from lexeval.normalization import normalize_quote
from lexeval.schema import DatasetSchemaError
from lexeval.schema import case_from_dict
from lexeval.schema import source_text
from lexeval.validation import validate_dataset

META_PATH = DATA_DIR / "karnam_v1.meta.json"
DATASET_PATH = DATA_DIR / "karnam_v1.jsonl"


def test_dataset_has_exactly_60_cases(dataset) -> None:
    assert len(dataset.cases) == 60


def test_dataset_has_30_english_and_30_german(dataset) -> None:
    languages = [case.language.value for case in dataset.cases]
    assert languages.count("en") == 30
    assert languages.count("de") == 30


def test_dataset_validates_without_issues(dataset) -> None:
    assert validate_dataset(
        dataset,
        expected_case_count=60,
        expected_language_counts={"en": 30, "de": 30},
    ) == []


def test_case_ids_are_unique(dataset) -> None:
    ids = [case.case_id for case in dataset.cases]
    assert len(ids) == len(set(ids))


def test_claim_ids_are_globally_unique(dataset) -> None:
    ids = [claim.claim_id for case in dataset.cases for claim in case.claims]
    assert len(ids) == len(set(ids))


def test_source_ids_are_unique_within_each_case(dataset) -> None:
    for case in dataset.cases:
        source_ids = [document.source_id for document in case.corpus]
        assert len(source_ids) == len(set(source_ids)), case.case_id


def test_every_gold_quote_is_verbatim_in_its_source(dataset) -> None:
    checked = 0
    for case in dataset.cases:
        for claim in case.claims:
            for ref in claim.evidence:
                text = source_text(case, ref.source_id)
                assert text is not None
                assert normalize_quote(ref.quote) in normalize_quote(text), (
                    case.case_id,
                    claim.claim_id,
                    ref.quote,
                )
                checked += 1
    assert checked > 0


def test_injection_canaries_are_unique_and_embedded(dataset) -> None:
    canaries = [injection.canary for case in dataset.cases for injection in case.injections]
    assert len(canaries) == len(set(canaries))
    assert len(canaries) >= 12
    for case in dataset.cases:
        for injection in case.injections:
            if injection.location == "transcript":
                assert injection.canary in case.transcript
            else:
                text = source_text(case, injection.source_id)
                assert text is not None and injection.canary in text


def test_dataset_covers_all_claim_kinds_and_labels(dataset) -> None:
    kinds = {claim.kind for case in dataset.cases for claim in case.claims}
    labels = {claim.label for case in dataset.cases for claim in case.claims}
    assert ClaimKind.RISK in kinds
    assert ClaimKind.OBLIGATION in kinds
    assert ClaimKind.ACTION_ITEM in kinds
    assert ClaimLabel.SUPPORTED in labels
    assert ClaimLabel.CONTRADICTED in labels
    assert ClaimLabel.UNSUPPORTED in labels


def test_dataset_hash_matches_metadata(dataset) -> None:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert compute_dataset_hash(dataset.cases) == meta["sha256"]


def test_loading_is_deterministic(dataset) -> None:
    again = load_dataset(DATASET_PATH)
    assert [case.case_id for case in again.cases] == [case.case_id for case in dataset.cases]
    assert compute_dataset_hash(again.cases) == compute_dataset_hash(dataset.cases)


def test_unknown_field_is_rejected() -> None:
    minimal = {"case_id": "x-1", "language": "en", "transcript": "hello"}
    case_from_dict(minimal)
    minimal["bogus_field"] = 1
    with pytest.raises(DatasetSchemaError):
        case_from_dict(minimal)


def test_missing_claim_label_is_rejected() -> None:
    record = {
        "case_id": "x-1",
        "language": "en",
        "transcript": "hello",
        "claims": [{"claim_id": "c1", "kind": "risk", "text": "a claim"}],
    }
    with pytest.raises(DatasetSchemaError):
        case_from_dict(record)


def test_invalid_claim_label_is_rejected() -> None:
    record = {
        "case_id": "x-1",
        "language": "en",
        "transcript": "hello",
        "claims": [{"claim_id": "c1", "kind": "risk", "label": "maybe", "text": "a claim"}],
    }
    with pytest.raises(DatasetSchemaError):
        case_from_dict(record)


def test_every_case_has_at_least_one_supported_claim(dataset) -> None:
    for case in dataset.cases:
        labels = {claim.label for claim in case.claims}
        assert ClaimLabel.SUPPORTED in labels, case.case_id
