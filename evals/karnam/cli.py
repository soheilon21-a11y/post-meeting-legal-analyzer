"""Command-line entry point for LexEval KARNAM runs.

Modes:
- ``replay``: evaluate the recorded replay fixtures (offline, no Ollama).
- ``live``: index/retrieve/generate live through the real adapters.
- ``compare``: run the one-factor comparison (live adapters).

Live modes default to an explicit ``--limit`` so full 60-case runs are never
launched accidentally.  Reports are always labelled incomplete when a limit is
active.
"""

from __future__ import annotations

import argparse
import tempfile
from datetime import UTC
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from evals.karnam.config import DATA_DIR
from evals.karnam.config import FIXTURES_DIR
from evals.karnam.config import load_config
from evals.karnam.telemetry import Pricing

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lexeval.schema import Case


def _run_config(args: argparse.Namespace) -> object:
    from evals.karnam.runner import RunConfig

    return RunConfig(
        top_k=args.top_k,
        score_threshold=args.score_threshold,
        model_name=(args.models or ["default"])[0],
        embedding_model=args.embedding_model,
        prompt_id=args.prompt_id,
        chunking_id=args.chunking_id,
        chunk_size_tokens=args.chunk_size_tokens,
        chunk_overlap_tokens=args.chunk_overlap_tokens,
        temperature=args.temperature,
        seed=args.seed,
        output_limit=args.output_limit,
        pricing=Pricing(
            input_per_1k=args.input_price,
            output_per_1k=args.output_price,
        ),
    )


def _write_reports(
    out_dir: Path,
    records: Sequence[object],
    manifest: object,
    comparison: object | None = None,
) -> dict:
    from evals.karnam import reports

    reports.write_cases_jsonl(out_dir / "cases.jsonl", records)
    reports.write_json(out_dir / "manifest.json", reports.manifest_to_dict(manifest))
    summary = reports.build_summary(records, manifest, comparison=comparison)
    reports.write_json(out_dir / "summary.json", summary)
    reports.write_report_md(out_dir / "report.md", summary)
    return summary


def _run_replay(args: argparse.Namespace, out_dir: Path) -> int:
    from evals.karnam.manifest import build_manifest
    from evals.karnam.replay import run_replay
    from lexeval.loading import load_dataset
    from lexeval.loading import load_replays
    from lexeval.validation import validate_dataset

    dataset = load_dataset(DATA_DIR / "karnam_v1.jsonl")
    issues = validate_dataset(
        dataset, expected_case_count=60, expected_language_counts={"en": 30, "de": 30}
    )
    if issues:
        for issue in issues:
            print(f"dataset validation error: {issue}")
        return 1

    config = load_config()
    replays = load_replays(FIXTURES_DIR / "replays.jsonl")
    records = run_replay(dataset, replays, config)
    manifest = build_manifest(
        dataset=dataset,
        config=_run_config(args),
        mode="replay",
        limit=None,
        complete=True,
    )
    summary = _write_reports(out_dir, records, manifest)

    if args.gate:
        return _run_gate(args, out_dir, summary)
    return 0


def _run_gate(args: argparse.Namespace, out_dir: Path, summary: dict) -> int:
    from evals.karnam import reports
    from evals.karnam.baseline import load_baseline
    from evals.karnam.gates import evaluate_gates
    from evals.karnam.gates import load_gate_config

    gate_config = load_gate_config(args.gate_config)
    baseline = load_baseline(args.baseline)
    result = evaluate_gates(summary, baseline, gate_config)
    reports.write_json(out_dir / "gate.json", result.to_dict())
    for check in result.checks:
        print(f"[{'PASS' if check.passed else 'FAIL'}] {check.category}: {check.detail}")
    print(f"gate {'PASSED' if result.passed else 'FAILED'}")
    return 0 if result.passed else 1


def _run_live(args: argparse.Namespace, out_dir: Path, *, compare: bool) -> int:
    from app.core.config import get_settings
    from app.infrastructure.ai.tokenizers.simple_tokenizer import SimpleTokenizer
    from app.infrastructure.embeddings.ollama_embeddings import OllamaEmbeddings
    from app.infrastructure.llm.ollama_analysis import OllamaAnalysisGeneration
    from evals.karnam.live import IsolatedQdrantIndexFactory
    from evals.karnam.manifest import build_manifest
    from evals.karnam.runner import select_stratified
    from lexeval.loading import load_dataset

    dataset = load_dataset(DATA_DIR / "karnam_v1.jsonl")
    karnam_config = load_config()
    run_config = _run_config(args)
    settings = get_settings()

    models = list(args.models) if args.models else [run_config.model_name]

    index_factory = IsolatedQdrantIndexFactory(
        dimension=settings.ai.embedding_dimension,
        local_path=Path(tempfile.gettempdir()) / f"lexeval-qdrant-{datetime.now(UTC).timestamp():.0f}",
    )
    generation_factory = lambda model: OllamaAnalysisGeneration(model_name=model)  # noqa: E731

    cases = select_stratified(dataset.cases, args.limit)
    complete = args.limit is None

    try:
        if compare:
            from evals.karnam.comparison import ComparisonConfig
            from evals.karnam.comparison import ComparisonRunner
            from evals.karnam.runner import LiveHarness

            harness = LiveHarness(
                dataset=dataset,
                config=run_config,
                embeddings=OllamaEmbeddings(model_name=run_config.embedding_model),
                index_factory=index_factory.create,
                generation_factory=generation_factory,
                tokenizer=SimpleTokenizer(),
                karnam_config=karnam_config,
            )
            comparison_config = ComparisonConfig(
                baseline_model=models[0],
                model_b=models[1] if len(models) > 1 else models[0],
                baseline_prompt=args.prompt_id,
                prompt_b=args.prompt_id_b,
                baseline_chunking=args.chunking_id,
                chunking_b=args.chunking_id_b,
            )
            import asyncio

            comparison = asyncio.run(ComparisonRunner(harness, comparison_config).run(cases))
            records = comparison.baseline
            manifest = build_manifest(
                dataset=dataset,
                config=run_config,
                mode="compare",
                limit=args.limit,
                complete=complete,
            )
            _write_reports(out_dir, records, manifest, comparison=comparison)
        else:
            from evals.karnam.runner import LiveHarness

            harness = LiveHarness(
                dataset=dataset,
                config=run_config,
                embeddings=OllamaEmbeddings(model_name=run_config.embedding_model),
                index_factory=index_factory.create,
                generation_factory=generation_factory,
                tokenizer=SimpleTokenizer(),
                karnam_config=karnam_config,
            )
            import asyncio

            records = asyncio.run(_collect(harness, cases))
            manifest = build_manifest(
                dataset=dataset,
                config=run_config,
                mode="live",
                limit=args.limit,
                complete=complete,
            )
            _write_reports(out_dir, records, manifest)
    finally:
        index_factory.cleanup()
    return 0


async def _collect(harness: object, cases: Sequence[Case]) -> list[object]:
    records = []
    for case in cases:
        records.append(await harness.run_case(case))
    return records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lexeval-karnam")
    parser.add_argument("--mode", choices=["replay", "live", "compare"], default="replay")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="stratified smoke subset size (contains both languages and a representative injection subset)",
    )
    parser.add_argument("--models", nargs="+", default=None, help="one or two installed models")
    parser.add_argument("--output", default=None, help="output directory")
    parser.add_argument("--prompt-id", default="current")
    parser.add_argument("--prompt-id-b", default="grounded-v1")
    parser.add_argument("--chunking-id", default="structure")
    parser.add_argument("--chunking-id-b", default="fixed-token")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--score-threshold", type=float, default=None)
    parser.add_argument("--embedding-model", default="nomic-embed-text")
    parser.add_argument("--chunk-size-tokens", type=int, default=512)
    parser.add_argument("--chunk-overlap-tokens", type=int, default=64)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output-limit", type=int, default=512)
    parser.add_argument("--input-price", type=float, default=None)
    parser.add_argument("--output-price", type=float, default=None)
    parser.add_argument("--gate", action="store_true", help="run the quality gate after replay")
    parser.add_argument(
        "--baseline",
        default=str(Path("evals/data/karnam_baseline.json")),
        help="versioned baseline file for the gate",
    )
    parser.add_argument(
        "--gate-config",
        default=str(Path("evals/config/gates.json")),
        help="versioned gate config file",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_dir = Path(args.output) if args.output else Path("evals/runs") / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "replay":
        return _run_replay(args, out_dir)
    return _run_live(args, out_dir, compare=args.mode == "compare")


if __name__ == "__main__":
    raise SystemExit(main())
