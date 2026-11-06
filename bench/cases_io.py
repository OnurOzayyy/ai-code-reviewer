"""Load benchmark cases from bench/cases/<id>/{case.json, change.diff}."""

from __future__ import annotations

import json
from pathlib import Path

CASES_DIR = Path(__file__).resolve().parent / "cases"
RULES_PATH = Path(__file__).resolve().parent.parent / "rules" / "review_rules.md"


def load_cases(ids: list[str] | None = None) -> list[dict]:
    cases = []
    for path in sorted(CASES_DIR.glob("*/case.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        case["diff_path"] = str(path.parent / "change.diff")
        if ids is None or case["id"] in ids:
            cases.append(case)
    if ids is not None:
        missing = set(ids) - {c["id"] for c in cases}
        if missing:
            raise SystemExit(f"unknown case ids: {sorted(missing)}")
    return cases


def read_diff(case: dict) -> str:
    return Path(case["diff_path"]).read_text(encoding="utf-8")


def read_rules() -> str:
    return RULES_PATH.read_text(encoding="utf-8")
