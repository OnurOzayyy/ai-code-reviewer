"""The shared output contract for every reviewer configuration (B0, B1, B2)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

SEVERITIES = ("high", "medium", "low")

# Shown to the model verbatim, so every configuration is asked for the same thing.
OUTPUT_SPEC = """Reply with one JSON object and nothing else:
{"findings": [
  {"file": "path/relative/to/repo/root.py",
   "line": 123,
   "severity": "high" | "medium" | "low",
   "title": "one-line summary of the problem",
   "explanation": "why this is a defect: the input or state that triggers it and what goes wrong",
   "evidence": "the exact line(s) of code the finding is about, copied verbatim from the diff or the repository",
   "suggested_fix": "a concrete change"}
]}
Report only real defects that change behavior (wrong results, crashes, broken callers or contracts, security problems). Do not report style, naming, missing docs or tests.
"line" is a line number in the new version of "file" (after the change). Use the line the problem is on; for a broken caller, you may cite the caller.
If the change has no defects, reply {"findings": []}."""


@dataclass
class Finding:
    file: str
    line: int
    severity: str
    title: str
    explanation: str = ""
    evidence: str = ""
    suggested_fix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class ParseError(ValueError):
    pass


def normalize_path(path: str) -> str:
    path = path.strip().replace("\\", "/")
    for prefix in ("./", "a/", "b/", "/"):
        if path.startswith(prefix):
            path = path[len(prefix):]
    return path


def _extract_json(text: str):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start == -1:
            raise ParseError("no JSON object in the reply")
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
            return obj
        except json.JSONDecodeError as exc:
            raise ParseError(f"invalid JSON: {exc}") from exc


extract_json = _extract_json  # public name, used by the B2 agent to read tool calls


def parse_findings(text: str) -> list[Finding]:
    """Parse and validate a model reply. Raises ParseError with a reason the model can act on."""
    data = _extract_json(text)
    if isinstance(data, list):
        data = {"findings": data}
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise ParseError('expected an object with a "findings" list')
    out: list[Finding] = []
    for i, item in enumerate(data["findings"]):
        if not isinstance(item, dict):
            raise ParseError(f"findings[{i}] is not an object")
        missing = [k for k in ("file", "line", "severity", "title") if k not in item]
        if missing:
            raise ParseError(f"findings[{i}] is missing {missing}")
        try:
            line = int(item["line"])
        except (TypeError, ValueError) as exc:
            raise ParseError(f"findings[{i}].line is not an integer") from exc
        severity = str(item["severity"]).lower().strip()
        if severity not in SEVERITIES:
            severity = {"critical": "high", "major": "high", "minor": "low", "info": "low"}.get(severity, "medium")
        out.append(
            Finding(
                file=normalize_path(str(item["file"])),
                line=line,
                severity=severity,
                title=str(item["title"]),
                explanation=str(item.get("explanation", "")),
                evidence=str(item.get("evidence", "")),
                suggested_fix=str(item.get("suggested_fix", "")),
            )
        )
    return out
