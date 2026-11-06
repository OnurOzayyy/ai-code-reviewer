"""Check every case against the repository's own test suite.

    uv run python -m bench.validate            # all cases
    uv run python -m bench.validate mm-d01     # some cases

A defect case is valid when the unchanged repository passes its suite and the
changed one fails at least one test; a clean case is valid when the changed
repository still passes. Results (with the failing test ids) are written to
bench/validation.json, which the evaluation reports alongside the labels.

This runs the benchmark repository's tests, i.e. its code, on your machine. The
repositories are pinned public projects (see bench/repos.py). Tests run in a
separate virtual environment under workdir/venvs/ that holds only the test
dependencies, with the case's source put first on PYTHONPATH.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from bench.cases_io import load_cases
from bench.repos import REPOS, WORKDIR, checkout_base, checkout_case

OUT = Path(__file__).resolve().parent / "validation.json"


def _venv(name: str) -> Path:
    venv = WORKDIR / "venvs" / name
    python = venv / "bin" / "python"
    if not python.exists():
        subprocess.run(["uv", "venv", "--quiet", "--python", "3.12", str(venv)], check=True)
        subprocess.run(["uv", "pip", "install", "--quiet", "--python", str(python), *REPOS[name]["test_deps"]], check=True)
    return python


def run_suite(python: Path, checkout: Path, repo: dict) -> tuple[int, list[str], str]:
    env = dict(os.environ)
    env.pop("OPENROUTER_API_KEY", None)  # the tests never need it
    env["PYTHONPATH"] = str(checkout / repo["pythonpath"])
    proc = subprocess.run(
        [str(python), *repo["test_cmd"]], cwd=checkout, env=env, capture_output=True, text=True, timeout=900
    )
    failed = [line.split(" ", 2)[1] for line in proc.stdout.splitlines() if line.startswith(("FAILED ", "ERROR "))]
    summary = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr.strip()[-300:]
    return proc.returncode, failed, summary


def main(argv: list[str]) -> int:
    cases = load_cases(argv or None)
    results = json.loads(OUT.read_text()) if OUT.exists() else {}
    ok = True
    for name in sorted({c["repo"] for c in cases}):
        python = _venv(name)
        code, failed, summary = run_suite(python, checkout_base(name), REPOS[name])
        print(f"[base {name}] exit={code} {summary}")
        if code != 0:
            print(f"  the unchanged repository already fails: {failed[:5]}")
            return 1
    for case in cases:
        repo = REPOS[case["repo"]]
        checkout = checkout_case(case, Path(case["diff_path"]), fresh=True)
        code, failed, summary = run_suite(_venv(case["repo"]), checkout, repo)
        expect_fail = case["kind"] == "defect"
        valid = (code != 0 and bool(failed)) if expect_fail else code == 0
        ok &= valid
        results[case["id"]] = {"valid": valid, "exit_code": code, "failing_tests": failed, "summary": summary}
        mark = "ok  " if valid else "FAIL"
        print(f"[{mark}] {case['id']} ({case['kind']}): {summary}")
        if failed:
            for test in failed[:3]:
                print(f"         {test}")
    OUT.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(Path.cwd()) if OUT.is_relative_to(Path.cwd()) else OUT}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
