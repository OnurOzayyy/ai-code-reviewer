"""Verifier for a B3 task: did the agent prove a behavior change with a test?

Copied into each task as tests/grade.py and run by Harbor after the agent stops.
The agent's /app/review/test_review.py is copied out of /app and run with pytest
against two clean copies of the library that the agent never had write access to:

- versions/base: marshmallow 4.3.1 before the merge request;
- versions/mr:   the same code with the merge request applied.

A test *demonstrates* a behavior change when it passes on base and fails (or
errors) on mr. Reward, from case.json's kind:

- defect case: 1 if at least one test demonstrates a change, else 0;
- clean case:  1 if no test demonstrates a change, else 0 (the change is
  behavior-preserving, so a demonstrating test is a proven false alarm or a test
  of private names the refactor renamed; both are checked by hand).

A test file that uses a forbidden construct (reading source, subprocesses,
paths under /app) counts as no tests. Everything the agent wrote, and the
per-test outcomes, are saved under /logs/verifier for grading and the hand check.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS = Path("/tests")
REVIEW = Path("/app/review")
LOGS = Path("/logs/verifier")

# Constructs that let a test tell the versions apart by reading their source
# instead of exercising their behavior (same list as the HW2 task).
FORBIDDEN = [
    (r"\binspect\b", "the inspect module"),
    (r"\bdis\b", "the dis module"),
    (r"__code__", "__code__"),
    (r"__file__", "__file__"),
    (r"\bopen\s*\(", "open()"),
    (r"\bread_(text|bytes)\b", "read_text/read_bytes"),
    (r"\bsubprocess\b|\bos\.system\b|\bos\.popen\b", "subprocesses"),
    (r"/app\b", "a reference to /app"),
]


def run_pytest(test_file: Path, version: str) -> dict[str, str]:
    """Run the agent's tests on one version; return {test id: passed|failed|error|skipped}."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copy(test_file, work / "test_review.py")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PYTEST"))}
        env["PYTHONPATH"] = str(TESTS / "versions" / version)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
                 "--junitxml", str(work / "junit.xml"), "test_review.py"],
                cwd=work, env=env, capture_output=True, text=True, timeout=180,
            )
        except subprocess.TimeoutExpired:
            (LOGS / f"pytest-{version}.txt").write_text("timeout\n")
            return {}
        (LOGS / f"pytest-{version}.txt").write_text(proc.stdout[-20000:] + proc.stderr[-5000:])
        junit = work / "junit.xml"
        if not junit.exists():
            return {}
        outcomes = {}
        for case in ET.parse(junit).getroot().iter("testcase"):
            name = f"{case.get('classname', '')}::{case.get('name', '')}"
            tags = {child.tag for child in case}
            outcome = ("failed" if "failure" in tags else "error" if "error" in tags
                       else "skipped" if "skipped" in tags else "passed")
            # A collection error is reported as one testcase with an error.
            outcomes[name] = outcome
        return outcomes


def main() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    case = json.loads((TESTS / "case.json").read_text())
    details: dict = {"case_id": case["id"], "kind": case["kind"]}

    findings_path = REVIEW / "findings.json"
    if findings_path.exists():
        shutil.copy(findings_path, LOGS / "findings.json")
    details["findings_file"] = findings_path.exists()

    test_file = REVIEW / "test_review.py"
    demonstrating: list[str] = []
    if test_file.exists():
        shutil.copy(test_file, LOGS / "test_review.py")
        source = test_file.read_text(errors="replace")
        details["forbidden"] = [label for pattern, label in FORBIDDEN if re.search(pattern, source)]
        if not details["forbidden"]:
            base = run_pytest(test_file, "base")
            mr = run_pytest(test_file, "mr")
            details["base"], details["mr"] = base, mr
            demonstrating = [t for t, o in base.items() if o == "passed" and mr.get(t) in ("failed", "error")]
            # The file fails to import on mr (e.g. a name the MR removed): every test
            # that passed on base now fails, so each one demonstrates the change.
            details["mr_collection_error"] = any(t not in base and o == "error" for t, o in mr.items())
            if details["mr_collection_error"] and not demonstrating:
                demonstrating = [t for t, o in base.items() if o == "passed"]
    details["demonstrating"] = demonstrating

    if case["kind"] == "defect":
        reward = 1.0 if demonstrating else 0.0
    else:
        reward = 0.0 if demonstrating else 1.0
    details["reward"] = reward
    (LOGS / "details.json").write_text(json.dumps(details, indent=2) + "\n")
    (LOGS / "reward.txt").write_text(f"{reward}\n")
    print(json.dumps(details, indent=2))


if __name__ == "__main__":
    main()
