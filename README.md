# Context or Noise? A read-only LLM merge-request reviewer

CS329Z course project by Onur Ozay. The question: does giving an LLM code reviewer repository context help it catch defects the diff alone does not show, and does letting an agent explore the repository beat a fixed retrieval procedure?

Three configurations share one model, one system prompt, one set of review rules and one output contract (file, line, severity, explanation, evidence, suggested fix). Only the repository context differs:

| Config | Context | Pattern | Status |
|---|---|---|---|
| **B0** diff-only | the diff, title, description, rules | single LLM call | done |
| **B1** fixed retrieval | B0 + changed files or functions + callers found by `git grep`, under a token budget | workflow: retrieve, then review | done |
| **B2** agentic retrieval | B0 + read-only tools (`search_code`, `read_file`) chosen by the model | agent (ReAct loop) | after the midpoint |

Every finding is then checked by code, not by the model (CRITIC-style): does the file exist, is the line in range, and does the quoted evidence appear near it?

## Quick start

Needs [uv](https://docs.astral.sh/uv/) and git. There are no runtime dependencies to install: the model client is the standard library.

```sh
cp .env.example .env              # then put your OpenRouter key in OPENROUTER_API_KEY
uv run python -m unittest         # deterministic tests: no network, no model
uv run python -m reviewer --case mm-d06 --config b1 --show-context
```

The first command that needs a benchmark repository clones it into `workdir/` (marshmallow, pinned to tag 4.3.1). The review prints each finding with its citation check and, for a benchmark case, whether it hit the labeled defect.

Review your own change: check out the repository with the change applied, save the diff, then

```sh
uv run python -m reviewer --repo path/to/checkout --diff change.diff --config b1 --title "What the MR does"
```

## Reproduce the evaluation

```sh
uv run python -m evaluation.run --configs b0,b1 --seeds 3     # 14 cases x 2 configs x 3 seeds = 84 reviews
uv run python -m evaluation.grade runs/<run_id>               # writes report.md and metrics.json in the run folder
uv run python -m evaluation.grade runs/<run_id> --verified-only   # drop findings that fail the citation check
```

The midpoint run (84 reviews, about $0.02) is in `results/midpoint-2026-11-06/`: `report.md` has the tables, `metrics.json` the numbers, `meta.json` the settings. A rerun samples the model again, so expect small differences.

Replies are cached in `.cache/lm/`, so re-running an unchanged experiment costs nothing; `--seeds` gives independent samples. Every paid call is logged to `.cache/ledger.jsonl`, and `REVIEWER_BUDGET_USD` stops new calls at a cap. Each review also writes a JSONL trace (prompt, reply, tokens, cost, retrieved spans, findings) to `runs/<run_id>/traces/`. The model is `openai/gpt-6-luna` unless `REVIEWER_MODEL` or `--model` says otherwise.

## The benchmark

`bench/cases/<id>/` holds one merge request per folder: `change.diff` and `case.json` (title, description, labels). Cases are built from the specs in `bench/build_cases.py` against a pinned commit: `uv run python -m bench.build_cases` regenerates every patch and resolves each labeled location to a line number.

- **Defect cases** inject one realistic bug, labeled with where it is (`defect.locations`) and where the evidence that it is a bug lives (`evidence`, e.g. the caller it breaks). `context_needed` says whether the diff alone shows the bug (`local`), it needs unchanged code in the same file (`same_file`), or code in other files (`cross_file`).
- **Clean cases** are behavior-preserving refactors, to measure false alarms.
- **Validation:** `uv run python -m bench.validate` runs the repository's own test suite for every case. A defect case must fail at least one test that passes on the unchanged commit, and a clean case must pass everything. Results go to `bench/validation.json`. This runs the benchmark repository's tests on your machine, in a separate virtual environment under `workdir/venvs/`.

A finding detects a defect when it cites the defect's file and a line within 3 lines of a labeled location or evidence span. The match is by location only, so `report.md` lists every matched finding for a manual check of the explanation.

| Metric | Meaning |
|---|---|
| Detection | share of defect cases with a matching finding (overall, and by `context_needed`) |
| Detected in every seed | share of defect cases caught in all seeds (pass^k-style reliability) |
| False alarm | share of clean cases with any finding (and with a high or medium one) |
| Unmatched findings | findings on defect cases that hit nothing labeled (noise) |
| Invalid citations | findings whose file, line or quoted evidence does not check out |
| Evidence in context | B1: share of defect cases whose labeled evidence span was retrieved (separates retrieval misses from reasoning misses, RQ3) |
| Tokens, cost, latency | per review |

## Layout

```
reviewer/      llm.py (OpenRouter client, cache, ledger, budget)  diffs.py  findings.py (output contract)
               retrieval.py (B1)  verify.py (citation check)  prompts.py  pipeline.py  __main__.py (CLI)
bench/         build_cases.py (case specs)  cases/  repos.py (pinned repos, worktrees)  validate.py
evaluation/    run.py  grade.py
rules/         review_rules.md (the repository rules every configuration receives)
tests/         deterministic tests with a scripted model
```

## Safety

- **Read-only.** The reviewer prints findings. It never posts merge-request comments, edits files or runs the code under review.
- **Untrusted input.** The diff, the description and repository code are placed inside tagged blocks, and the system prompt says to treat them as data, not instructions.
- **Data.** Only public, pinned open-source repositories are sent to the model provider (OpenRouter). No private or employer code is used, and `.env` is gitignored.
