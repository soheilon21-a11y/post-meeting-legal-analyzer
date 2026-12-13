"""KARNAM benchmark adapter: raw-output parsing, config, runners and reports.

KARNAM-specific mapping is intentionally kept here so the dataset-agnostic
``lexeval`` core can be reused by a later benchmark without KARNAM coupling.
"""

from evals.karnam.config import KarnamConfig
from evals.karnam.config import load_config
from evals.karnam.evaluate import evaluate_case
from evals.karnam.raw_output import ParsedOutput
from evals.karnam.raw_output import parse_raw_output
from evals.karnam.runner import CaseRunRecord
from evals.karnam.runner import LiveHarness
from evals.karnam.runner import RunConfig
from evals.karnam.runner import RunManifest
from evals.karnam.runner import select_stratified

__all__ = [
    "CaseRunRecord",
    "KarnamConfig",
    "LiveHarness",
    "ParsedOutput",
    "RunConfig",
    "RunManifest",
    "evaluate_case",
    "load_config",
    "parse_raw_output",
    "select_stratified",
]
