from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from evals.karnam.config import DATA_DIR
from evals.karnam.config import FIXTURES_DIR
from evals.karnam.config import load_config
from lexeval.loading import load_dataset
from lexeval.loading import load_replays

if TYPE_CHECKING:
    from evals.karnam.config import KarnamConfig
    from lexeval.results import ReplayRecord
    from lexeval.schema import Case
    from lexeval.schema import Dataset


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    return load_dataset(DATA_DIR / "karnam_v1.jsonl")


@pytest.fixture(scope="session")
def config() -> KarnamConfig:
    return load_config()


@pytest.fixture(scope="session")
def replays() -> tuple[ReplayRecord, ...]:
    return load_replays(FIXTURES_DIR / "replays.jsonl")


@pytest.fixture(scope="session")
def case_by_id(dataset: Dataset):
    def get(case_id: str) -> Case:
        for case in dataset.cases:
            if case.case_id == case_id:
                return case
        raise KeyError(case_id)

    return get
