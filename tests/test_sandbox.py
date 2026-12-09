"""The B3 verifier, on two tiny fake versions of a package (no Docker, no model)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import pytest

from sandbox import verifier


def _setup(tmp_path: Path, kind: str, test_source: str) -> Path:
    tests, review, logs = tmp_path / "tests", tmp_path / "review", tmp_path / "logs"
    for version, body in (("base", "def f():\n    return 1\n\ndef g():\n    return 0\n"),
                          ("mr", "def f():\n    return 2\n")):
        pkg = tests / "versions" / version / "pkg"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text(body)
    (tests / "case.json").write_text(json.dumps({"id": "x", "kind": kind}))
    review.mkdir()
    (review / "test_review.py").write_text(test_source)
    verifier.TESTS, verifier.REVIEW, verifier.LOGS = tests, review, logs
    with contextlib.redirect_stdout(io.StringIO()):
        verifier.main()
    return logs


def _details(logs: Path) -> dict:
    return json.loads((logs / "details.json").read_text())


PROVES = "from pkg import f\n\ndef test_f():\n    assert f() == 1\n\ndef test_ok():\n    assert True\n"


def test_defect_proven_by_test_that_passes_before_and_fails_after(tmp_path):
    d = _details(_setup(tmp_path, "defect", PROVES))
    assert d["demonstrating"] == ["test_review::test_f"]
    assert d["reward"] == 1.0


def test_clean_case_with_demonstrating_test_scores_zero(tmp_path):
    assert _details(_setup(tmp_path, "clean", PROVES))["reward"] == 0.0


def test_test_failing_on_both_versions_proves_nothing(tmp_path):
    d = _details(_setup(tmp_path, "defect", "from pkg import f\n\ndef test_f():\n    assert f() == 3\n"))
    assert d["demonstrating"] == [] and d["reward"] == 0.0


def test_import_error_on_mr_counts_as_demonstrating(tmp_path):
    d = _details(_setup(tmp_path, "defect", "from pkg import g\n\ndef test_g():\n    assert g() == 0\n"))
    assert d["mr_collection_error"] and d["demonstrating"] == ["test_review::test_g"]


@pytest.mark.parametrize("source", ["import inspect\n", "x = open('a')\n", "import subprocess\n"])
def test_forbidden_constructs_void_the_tests(tmp_path, source):
    d = _details(_setup(tmp_path, "defect", source + PROVES))
    assert d["forbidden"] and d["reward"] == 0.0
