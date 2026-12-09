"""Which read-only reviews had the code of a failing test in context?

    uv run python -m evaluation.test_exposure results/final-2026-12-08

The repository's tests are the answer key: bench/validation.json lists, per defect
case, the tests the merge request makes fail. B0 sees only the merge request, and
B3 runs without the tests directory, but B1's retrieval and B2's tools can reach
test files like any other file. This script checks each defect review's context
spans (B1's retrieved spans, the agent's file reads) against the line ranges of the
failing test functions in the case checkout, and writes test_exposure.json to the
run folder. Only git and the Python parser run here; no model calls.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

from bench.cases_io import load_cases
from bench.repos import checkout_case

ROOT = Path(__file__).resolve().parent.parent
READ_ONLY = ("b1", "b2", "b2-nomask", "b2-explore")


def failing_test_ranges(case: dict, failing: list[str]) -> dict[str, list[tuple[int, int, str]]]:
    """Map each test file to the (start, end, name) of its failing test functions, in the case checkout."""
    checkout = checkout_case(case, Path(case["diff_path"]))
    by_file: dict[str, set[str]] = {}
    for test_id in failing:
        path, *_, name = test_id.split("::")
        by_file.setdefault(path, set()).add(re.sub(r"\[.*", "", name))
    ranges = {}
    for path, names in by_file.items():
        tree = ast.parse((checkout / path).read_text(encoding="utf-8"))
        ranges[path] = [(n.lineno, n.end_lineno, n.name) for n in ast.walk(tree)
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    return ranges


def main() -> None:
    run = Path(sys.argv[1])
    validation = json.loads((ROOT / "bench" / "validation.json").read_text())
    if isinstance(validation, dict):
        validation = [{"id": k, **v} for k, v in validation.items()]
    failing = {v["id"]: v["failing_tests"] for v in validation if v["failing_tests"]}
    cases = {c["id"]: c for c in load_cases(sorted(failing))}
    ranges = {cid: failing_test_ranges(cases[cid], tests) for cid, tests in failing.items()}

    reviews, exposed = 0, []
    for line in (run / "results.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["config"] not in READ_ONLY or row["case_id"] not in failing:
            continue
        reviews += 1
        seen = sorted({name for s in row.get("context_spans") or []
                       for lo, hi, name in ranges[row["case_id"]].get(s["file"], [])
                       if s["start"] <= hi and s["end"] >= lo})
        if seen:
            exposed.append({"case_id": row["case_id"], "config": row["config"], "seed": row["seed"], "tests": seen})
    out = {"read_only_defect_reviews": reviews, "exposed": sorted(exposed, key=lambda e: (e["case_id"], e["config"], e["seed"]))}
    (run / "test_exposure.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"{len(exposed)} of {reviews} read-only defect reviews had a failing test's code in context")
    for e in out["exposed"]:
        print(f"  {e['case_id']} {e['config']} s{e['seed']}: {', '.join(e['tests'])}")


if __name__ == "__main__":
    main()
