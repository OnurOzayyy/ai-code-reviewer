# Context or Noise? A read-only LLM merge-request reviewer

CS329Z course project by Onur Ozay. The question: does giving an LLM code reviewer repository context help it catch defects the diff alone does not show, and does letting an agent explore the repository beat a fixed retrieval procedure?

The configurations share one model, one system prompt, one set of review rules and one output contract (file, line, severity, explanation, evidence, suggested fix). Only the repository context differs:

| Config | Context | Pattern | Status |
|---|---|---|---|
| **B0** diff-only | the diff, title, description, rules | single LLM call | done |
| **B1** fixed retrieval | B0 + changed files or functions + callers found by `git grep`, under a token budget | workflow: retrieve, then review | done |
| **B2** agentic retrieval | B0 + read-only tools (`search_code`, `read_file`, `list_dir`) chosen by the model | agent (ReAct loop) | done |
| **B3** sandboxed agent | B0's inputs + a shell in a Docker container; must prove each finding with a test | general shell agent (mini-swe-agent) run with Harbor | done |

Every finding is then checked by code, not by the model (CRITIC-style): does the file exist, is the line in range, and does the quoted evidence appear near it?

**B2 in detail** (`reviewer/agent.py`). On each turn the model replies with one JSON object: a tool call (`{"thought", "tool", "args"}`) or the final findings. The tools are read-only and confined to the checkout: `search_code` is `git grep` (at most 30 matching lines), `read_file` returns numbered lines (at most 150 per call), and `list_dir` lists one directory. There are two budgets: at most 10 tool calls, and at most 12K tokens of tool output in view at once, the same as B1's context budget. That way B1 and B2 differ in how context is chosen, not in how much of it the model sees. Two variants differ only in what happens when that budget is full:

- `b2` masks the oldest `read_file` results with a one-line note, so the agent can keep exploring.
- `b2-nomask` is the ablation: it truncates the result that does not fit, and the agent must answer.
- `b2-explore` is `b2` with a minimum of 3 successful tool calls before the agent may answer: read the change, search for its callers, read one. In the full run, `b2` answered without any tool call in about half of its reviews, so this variant tests whether exploring more closes the gap with B1. An earlier answer gets a reminder; after two reminders it is accepted and counted as answered early.

Every file span the agent reads is recorded, so the evidence-in-context check (RQ3) works for B2 as it does for B1.

## Quick start

Needs [uv](https://docs.astral.sh/uv/) and git. There are no runtime dependencies to install: the model client is the standard library.

```sh
cp .env.example .env              # then put your OpenRouter key in OPENROUTER_API_KEY
uv run python -m unittest         # deterministic tests: no network, no model
uv run python -m reviewer --case mm-d06 --config b1 --show-context
uv run python -m reviewer --case mm-d02 --config b2-explore --show-context   # the agent: prints each tool call and its reason
```

The first command that needs a benchmark repository clones it into `workdir/` (marshmallow, pinned to tag 4.3.1). The review prints each finding with its citation check and, for a benchmark case, whether it hit the labeled defect. A B2 review costs about $0.001–0.003 on the default model. Replies are sampled, so a live review can differ from the paper's run: plain `b2` often answers without any tool call (one of the paper's findings), while `b2-explore` always makes at least three. mm-d02 was caught in every sample of the final run; mm-d01, the hardest cross-file case, only once in 15.

Review your own change: check out the repository with the change applied, save the diff, then

```sh
uv run python -m reviewer --repo path/to/checkout --diff change.diff --config b1 --title "What the MR does"
```

## Reproduce the evaluation

```sh
uv run python -m evaluation.run --configs b0,b1,b2,b2-nomask,b2-explore --seeds 3   # 14 cases x 5 configs x 3 seeds = 210 reviews
uv run python -m evaluation.grade runs/<run_id>               # writes report.md and metrics.json in the run folder
uv run python -m evaluation.grade runs/<run_id> --verified-only   # drop findings that fail the citation check
```

The final run (210 reviews: 5 configurations x 14 cases x 3 seeds) is in `results/final-2026-12-08/`: `report.md` has the tables, `metrics.json` the numbers, `meta.json` the settings and `results.jsonl` one row per review (findings, tool calls, context spans), so `uv run python -m evaluation.grade results/final-2026-12-08` regrades it without calling the model. Its B0 and B1 rows are the midpoint run's replies, replayed from the cache. `hand_check.json` records the hand check of every finding on a defect case (see The benchmark below): the 10 verdicts that differ from the automatic grader, each with its reason. The midpoint run (84 reviews, about $0.02) is in `results/midpoint-2026-11-06/`. A rerun samples the model again, so expect small differences.

Replies are cached in `.cache/lm/`, so re-running an unchanged experiment costs nothing; `--seeds` gives independent samples. Every paid call is logged to `.cache/ledger.jsonl`, and `REVIEWER_BUDGET_USD` stops new calls at a cap. Each review also writes a JSONL trace (prompt, reply, tokens, cost, retrieved spans, findings) to `runs/<run_id>/traces/`. The model is `openai/gpt-6-luna` unless `REVIEWER_MODEL` or `--model` says otherwise.

## The benchmark

`bench/cases/<id>/` holds one merge request per folder: `change.diff` and `case.json` (title, description, labels). Cases are built from the specs in `bench/build_cases.py` against a pinned commit: `uv run python -m bench.build_cases` regenerates every patch and resolves each labeled location to a line number.

- **Defect cases** inject one realistic bug, labeled with where it is (`defect.locations`) and where the evidence that it is a bug lives (`evidence`, e.g. the caller it breaks). `context_needed` says whether the diff alone shows the bug (`local`), it needs unchanged code in the same file (`same_file`), or code in other files (`cross_file`).
- **Clean cases** are behavior-preserving refactors, to measure false alarms.
- **Validation:** `uv run python -m bench.validate` runs the repository's own test suite for every case. A defect case must fail at least one test that passes on the unchanged commit, and a clean case must pass everything. Results go to `bench/validation.json`. This runs the benchmark repository's tests on your machine, in a separate virtual environment under `workdir/venvs/`.

A finding detects a defect when it cites the defect's file and a line within 3 lines of a labeled location or evidence span. The match is by location only, so `report.md` lists every matched finding for a manual check of the explanation. The paper reports hand-checked detection: a finding counts when its explanation names an input that really triggers the defect.

| Metric | Meaning |
|---|---|
| Detection | share of defect cases with a matching finding (overall, and by `context_needed`) |
| Detected in every seed | share of defect cases caught in all seeds (pass^k-style reliability) |
| False alarm | share of clean cases with any finding (and with a high or medium one) |
| Unmatched findings | findings on defect cases that hit nothing labeled (noise) |
| Invalid citations | findings whose file, line or quoted evidence does not check out |
| Evidence in context | B1: share of defect cases whose labeled evidence span was retrieved; B2: share whose evidence span the agent read with `read_file` (separates retrieval misses from reasoning misses, RQ3) |
| Tool calls, stops at a limit | B2: tool calls per review, and the share of reviews that ended at the step or context budget instead of answering on their own; for `b2-explore`, also the share that answered before the required tool calls |
| Tokens, cost, latency | per review |

## B3: the sandboxed reviewer (Harbor)

B0-B2 cannot run code. B3 asks what changes when the reviewer can. `sandbox/make_tasks.py` packages each case as a [Harbor](https://harborframework.com) task: a Docker image with marshmallow 4.3.1 (`HEAD~1`) and the merge request committed on top (`HEAD`), with the repository's test suite removed, because it is the answer key. A general shell agent (mini-swe-agent, same model and reasoning effort, at most 40 commands) gets the same rules, merge request and diff. It must write `/app/review/findings.json` in the B0-B2 format, plus a pytest file with a test for each finding that **passes before the change and fails on it**. The verifier (`sandbox/verifier.py`) runs that file against clean copies of both versions that the agent cannot touch.

Needs Docker and an OpenRouter key in `.env`. A full run is 42 trials (14 cases x 3) and took about 80 minutes:

```sh
uv run python -m sandbox.make_tasks                      # workdir/sandbox-tasks/<case>/
set -a; . ./.env; set +a; export PYTHONPATH=$PWD
uvx --python 3.12 --from harbor==0.18.0 harbor run -p workdir/sandbox-tasks \
    --agent-import-path sandbox.pinned_agent:MiniSweAgent -m openrouter/openai/gpt-6-luna \
    --ak config_file=sandbox/agent.yaml -k 3 -n 4 -o workdir/sandbox-jobs --job-name b3 -y
uv run python -m sandbox.summarize workdir/sandbox-jobs/b3 results/<run>   # writes results/<run>/b3/
```

The committed B3 run is in `results/final-2026-12-08/b3/`: `results.jsonl` (one row per trial), `trials/<case>__s<seed>/` (the agent's findings and tests, the verifier's per-test outcomes, and every shell command it ran), `audit.json` and `meta.json`. The agent needs the network for the model API. Harbor can restrict a container to one host, but not on Docker Desktop for macOS, whose kernel lacks `CONFIG_NFT_FIB_INET`. So the instruction forbids downloading marshmallow, and `sandbox.summarize` flags every command that could have reached the network (`audit.json`).

## LocAgent graph retrieval (no model calls)

`evaluation/locagent_reach.py` asks whether a code graph would have reached the evidence. It builds [LocAgent](https://github.com/gersteinlab/LocAgent)'s dependency graph for each defect case and walks its `invokes` edges two hops in both directions from the changed functions. It then reports whether the reached code covers a labeled evidence span, next to B1 and the agents. LocAgent is not a dependency: run it with a Python that has `networkx` and a LocAgent checkout (commit `4935b55` was used). The output is committed as `results/final-2026-12-08/locagent_reach.json`.

```sh
path/to/python -m evaluation.locagent_reach --locagent path/to/LocAgent --run results/final-2026-12-08
```

## Do the read-only reviewers see the answer key?

The repository's tests are the answer key. No reviewer runs them or sees their results, but B1's retrieval and B2's tools can read test files like any other file. `evaluation/test_exposure.py` finds the reviews that had the code of a failing test in context: 9 of the 96 read-only defect reviews, all on d02 and d04 (`results/final-2026-12-08/test_exposure.json`). To check that this does not drive the results, B1 and the three B2 configurations were rerun on a checkout with `tests/` removed from the files and the git index (`--hide-tests`). Detection moved by at most 2 of 24 samples and no false alarm changed. The rerun is in `results/final-2026-12-08/notests/`, with the hand check of every changed finding in its `hand_check.json`.

```sh
uv run python -m evaluation.test_exposure results/final-2026-12-08
uv run python -m evaluation.run --configs b1,b2,b2-nomask,b2-explore --seeds 3 --hide-tests   # about $0.14
```

## Paper

`paper/final.pdf` is the final report. Every number in it comes from the committed run, so it rebuilds without model calls:

```sh
uv run python paper/make_tables.py results/final-2026-12-08   # writes paper/tables/*.tex and paper/numbers.tex
cd paper && latexmk -pdf final.tex                            # needs a TeX distribution with pgfplots
```

`make_tables.py` applies the hand-check verdicts in `results/final-2026-12-08/hand_check.json`, and stops if a verdict no longer matches the automatic grade it overrides.

## Layout

```
reviewer/      llm.py (OpenRouter client, cache, ledger, budget)  diffs.py  findings.py (output contract)
               retrieval.py (B1)  agent.py (B2: tools and loop)  verify.py (citation check)
               prompts.py  pipeline.py  __main__.py (CLI)
bench/         build_cases.py (case specs)  cases/  repos.py (pinned repos, worktrees)  validate.py
evaluation/    run.py  grade.py  locagent_reach.py (graph retrieval, no model)  test_exposure.py
sandbox/       B3 with Harbor: make_tasks.py  verifier.py  summarize.py  pinned_agent.py  agent.yaml
rules/         review_rules.md (the repository rules every configuration receives)
tests/         deterministic tests with a scripted model
paper/         final.tex (the final report), make_tables.py (its tables and numbers), final.pdf
```

## Safety

- **Read-only.** The reviewer prints findings. It never posts merge-request comments, edits files or runs the code under review. B2's tools can only read: paths are resolved and must stay inside the checkout, `.git` is off limits, and no tool runs repository code.
- **B3 runs code only in a container.** The sandboxed agent executes repository code and its own tests inside a throwaway Docker container, never on the host, and it posts nothing. Its network is not restricted on macOS (see above), so its commands are audited.
- **Untrusted input.** The diff, the description and repository code (including B2's tool results) are placed inside tagged blocks, and the system prompt says to treat them as data, not instructions.
- **Data.** Only public, pinned open-source repositories are sent to the model provider (OpenRouter). No private or employer code is used, and `.env` is gitignored.
