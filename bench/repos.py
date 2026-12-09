"""Benchmark repositories, pinned to exact commits, and per-case checkouts.

Only git commands run here: nothing from a cloned repository is executed.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKDIR = ROOT / "workdir"

REPOS = {
    "marshmallow": {
        "url": "https://github.com/marshmallow-code/marshmallow.git",
        "commit": "c7b559a1fa3aba57ca6dba0ab336841c5038a782",  # tag 4.3.1
        "test_deps": ["pytest", "simplejson"],
        "test_cmd": ["-m", "pytest", "tests", "-q", "-rf", "--tb=no", "-p", "no:cacheprovider"],
        "pythonpath": "src",
    },
}


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def ensure_repo(name: str) -> Path:
    """Clone the repository once into workdir/repos/<name> and make sure the pinned commit exists."""
    repo = REPOS[name]
    path = WORKDIR / "repos" / name
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", repo["url"], str(path)], check=True)
    try:
        _git(path, "cat-file", "-e", f"{repo['commit']}^{{commit}}")
    except subprocess.CalledProcessError:
        _git(path, "fetch", "--quiet", "origin")
    return path


def checkout_case(case: dict, diff_path: Path, *, fresh: bool = False, hide_tests: bool = False) -> Path:
    """A worktree at the case's commit with its diff applied: what the reviewer sees.

    With hide_tests, the repository's tests/ directory is removed from the worktree and
    its index, so git grep, read_file and list_dir cannot reach the answer key's code.
    """
    base = ensure_repo(case["repo"])
    path = WORKDIR / ("cases-notests" if hide_tests else "cases") / case["id"]
    if path.exists() and not fresh:
        return path
    if path.exists():
        _git(base, "worktree", "remove", "--force", str(path))
        shutil.rmtree(path, ignore_errors=True)
    _git(base, "worktree", "prune")
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(base, "worktree", "add", "--detach", "--quiet", str(path), case["commit"])
    _git(path, "apply", "--whitespace=nowarn", str(diff_path.resolve()))
    if hide_tests:
        _git(path, "rm", "-r", "-q", "-f", "--ignore-unmatch", "tests")
        shutil.rmtree(path / "tests", ignore_errors=True)
    return path


def checkout_base(name: str) -> Path:
    """A worktree at the pinned commit with no change, for checking that the suite passes."""
    base = ensure_repo(name)
    path = WORKDIR / "cases" / f"_base-{name}"
    if not path.exists():
        _git(base, "worktree", "prune")
        path.parent.mkdir(parents=True, exist_ok=True)
        _git(base, "worktree", "add", "--detach", "--quiet", str(path), REPOS[name]["commit"])
    return path
