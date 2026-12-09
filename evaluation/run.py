"""Run reviewer configurations over the benchmark.

    uv run python -m evaluation.run --configs b0,b1 --seeds 3
    uv run python -m evaluation.run --configs b1 --cases mm-d01,mm-c01 --seeds 1
    uv run python -m evaluation.run --resume runs/20261103-2130   # finish an interrupted run

Writes runs/<run_id>/results.jsonl (one row per case x config x seed) and one
JSONL trace per review under runs/<run_id>/traces/. Then grade it with
`python -m evaluation.grade runs/<run_id>`.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from bench.cases_io import load_cases, read_diff, read_rules
from bench.repos import checkout_case
from reviewer.llm import LM, BudgetExceeded
from reviewer.pipeline import CONFIGS, ReviewInput, review

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", default="b0,b1")
    ap.add_argument("--seeds", type=int, default=1, help="independent samples per case and config")
    ap.add_argument("--cases", default=None, help="comma-separated case ids (default: all)")
    ap.add_argument("--model", default=None, help="OpenRouter model name (default: REVIEWER_MODEL or openai/gpt-6-luna)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--resume", default=None, help="an existing run directory to complete")
    ap.add_argument("--hide-tests", action="store_true",
                    help="review a checkout without the repository's tests/ directory (the answer key's code)")
    args = ap.parse_args()

    configs = [c.strip() for c in args.configs.split(",") if c.strip()]
    for c in configs:
        if c not in CONFIGS:
            raise SystemExit(f"unknown config {c!r}; available: {CONFIGS}")
    cases = load_cases(args.cases.split(",") if args.cases else None)
    lm = LM(args.model)
    rules = read_rules()

    run_dir = Path(args.resume) if args.resume else ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    results_path = run_dir / "results.jsonl"
    done = set()
    if results_path.exists():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if not row.get("error"):
                    done.add((row["case_id"], row["config"], row["seed"]))
    meta = {"model": lm.model, "reasoning_effort": lm.reasoning_effort, "json_mode": lm.json_mode, "configs": configs, "seeds": args.seeds,
            "cases": [c["id"] for c in cases], "hide_tests": args.hide_tests,
            "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    # Check out every case up front (git only), so worker threads never race on git.
    checkouts = {c["id"]: checkout_case(c, Path(c["diff_path"]), hide_tests=args.hide_tests) for c in cases}
    jobs = [(c, cfg, s) for c in cases for cfg in configs for s in range(args.seeds) if (c["id"], cfg, s) not in done]
    print(f"run {run_dir.name}: {len(jobs)} reviews to do ({len(done)} already done), model {lm.model}")

    lock = threading.Lock()

    def one(case: dict, config: str, seed: int) -> dict:
        inp = ReviewInput(repo=checkouts[case["id"]], diff=read_diff(case), title=case["title"],
                          description=case["description"], rules=rules)
        trace = run_dir / "traces" / f"{case['id']}__{config}__s{seed}.jsonl"
        try:
            res = review(inp, config, lm, sample=seed, trace_path=trace).to_dict()
        except BudgetExceeded:
            raise
        except Exception as exc:  # keep going; the row records the failure
            res = {"config": config, "findings": [], "verification": [], "error": f"{type(exc).__name__}: {exc}"}
        return {"case_id": case["id"], "seed": seed, "model": lm.model, **res}

    total_cost = 0.0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(one, *job) for job in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            row = fut.result()
            total_cost += row.get("cost_usd", 0.0) or 0.0
            with lock, open(results_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            status = row.get("error") or f"{len(row['findings'])} findings"
            print(f"[{i}/{len(jobs)}] {row['case_id']} {row['config']} s{row['seed']}: {status}")
    print(f"done. cost this session ${total_cost:.4f}. Grade with: uv run python -m evaluation.grade {run_dir}")


if __name__ == "__main__":
    main()
