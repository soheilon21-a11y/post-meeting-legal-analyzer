# LexEval CI (KARNAM)

Deterministic, offline evaluation of LLM/RAG quality for the
post-meeting-legal-analyzer, using a 60-case synthetic English/German golden
dataset.  Three phases exist: (1) dataset/metrics core, (2) live/replay runners
and comparisons, (3) replay CI, quality gates, history and trends.

## Setup

No extra dependencies are required for the replay/gate/history path — it is
stdlib-only.  Live evaluation additionally needs a local Ollama server, the
`ollama` package and an embedding model (see below).

## Replay regression (offline, deterministic)

Validates the dataset, evaluates the recorded replay fixtures and runs the gate
in one command (exits nonzero on failure):

```bash
python -m evals.karnam.cli --mode replay --gate --output out/
```

This writes `out/cases.jsonl`, `out/manifest.json`, `out/summary.json`,
`out/report.md` and `out/gate.json`.

## Quality gates

Thresholds/tolerances live in `evals/config/gates.json` (versioned).  The gate
compares the current summary against the versioned baseline
`evals/data/karnam_baseline.json`, keyed by dataset hash, run mode and config
signature.  It fails closed on a missing baseline, incomplete/smoke run,
infra_error, missing metric, null denominator, or hash/signature mismatch.

Run the gate standalone:

```bash
python -m evals.karnam.gates --summary out/summary.json \
  --baseline evals/data/karnam_baseline.json \
  --config evals/config/gates.json
```

Replay is deterministic, so any metric drift (including the infra-error count)
fails the gate; intentional changes require an explicit reviewed baseline
regeneration (see below).  Live evaluation is gated separately against a
reviewed live baseline; there is no live baseline yet.

## Metric semantics

Three citation/claim dimensions are reported separately; they are never
conflated:

- **Source integrity** (`citation_integrity_rate`): the fraction of citations
  whose declared source exists and whose quote is verbatim there.  This is
  evaluated for *all* citations, independent of claim matching.
- **Claim support** (`citation_correct_rate`): the fraction of citations that
  are integral *and* support the gold claim they were matched to.  It is scored
  only over citations of *matched* claims; citations of unmatched claims are
  unscored (`null`), never automatically incorrect.
- **Claim attribution**:
  - `unsupported_claim_rate` — claims matched to a gold `unsupported` claim
    (a proven fabrication).
  - `unmatched_claim_rate` — claims that matched no gold claim (support unknown;
    e.g. a paraphrase).  These are never presented as proven fabrications.
  - `claim_match_coverage` — the fraction of predicted claims that matched some
    gold claim, kept visible so a model cannot evade scoring via paraphrase.

`wrong_evidence` is assigned only when a claim is matched and its (real)
citations do not support that matched gold claim; a real citation on an
unmatched claim is never `wrong_evidence`.

## Baseline creation / intentional update

Baselines are only written by an explicit local command (never in CI):

```bash
python -m evals.karnam.baseline create --summary out/summary.json \
  --baseline-id karnam-replay-v2 \
  --output evals/data/karnam_baseline.json --force
```

`--force` is required to overwrite.  Review the diff before committing a
baseline change.

## History and trends

Append a successful result (summaries only — never raw prompts, transcripts or
per-case output) and render the last N runs:

```bash
python -m evals.karnam.history append --summary out/summary.json \
  --manifest out/manifest.json --history evals/history/runs.jsonl

python -m evals.karnam.history render --history evals/history/runs.jsonl --last 10
```

History is append-only and never auto-committed from PR CI.  Duplicate run IDs
are rejected; malformed lines are skipped; incomplete runs are flagged.

## Smoke vs full-60 semantics

- `--limit 12` (or any `--limit N`) selects a deterministic stratified smoke
  subset: both languages are guaranteed, and a representative subset of the 14
  injection cases is included (6 EN + 6 DE for N=12) — never all 14.
- `--limit` omitted / `None` runs all 60 cases.
- Reports from any limited run are labelled **INCOMPLETE** and fail the gate's
  completeness check, so smoke runs are never mistaken for a full result.

## GitHub branch protection (manual step)

The workflow is `.github/workflows/lexeval.yml`, job `replay-regression`.  To
enforce it as a required check, set branch protection to require the status
check named exactly:

```
LexEval CI / replay-regression
```

A failing workflow run alone does **not** configure branch protection; this must
be enabled manually in the repository settings (Settings → Branches → branch
protection rules → "Require status checks to pass before merging").

## Live / self-hosted evaluation (optional)

Two-model, two-prompt, two-chunking comparison (requires two already-installed
Ollama models and an embedding model):

```bash
python -m evals.karnam.cli --mode compare --limit 12 \
  --models model-a model-b --output out-compare/
```

Full 60-case live run (explicit; expensive):

```bash
python -m evals.karnam.cli --mode live --models model-a --output out-live/
```

Live runs use `temperature=0`, an explicit seed and output limit; this does not
guarantee bitwise reproducibility across Ollama builds or hardware.  For live
evaluation, prompt-injection success must fail the gate; absolute live
thresholds must be configured from a reviewed real baseline (none exists yet).
The hosted replay CI never measures live-model quality and never reports model
winners.

## Limitations

- The 60-case dataset is synthetic; claim matching is lexical (case-insensitive,
  punctuation-stripped containment) and cannot resolve negation, anaphora or
  paraphrases beyond provided aliases.
- Numeric normalization is locale-aware but treats ambiguous separators as
  non-facts and collapses thousands separators.
- Ollama token/timing telemetry is read from `prompt_eval_count`/`eval_count`;
  unavailable fields are represented as `null`, never estimated from whitespace.
- Cost is `null` unless explicit input/output pricing is configured.
