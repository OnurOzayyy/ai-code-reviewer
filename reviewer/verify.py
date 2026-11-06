"""Code-based verification of findings (CRITIC-style: check with a tool, not by self-review).

For each finding: does the file exist in the reviewed (post-change) repository,
is the line inside it, and does the quoted evidence actually appear near that
line? A finding that fails is a hallucinated or mislocated citation.
"""

from __future__ import annotations

import re
from pathlib import Path

from reviewer.findings import Finding

NEAR = 6  # lines either side of the cited line that the quote may sit on


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _quote_lines(evidence: str) -> list[str]:
    """The non-trivial lines of a quote, without diff markers or line-number gutters."""
    out = []
    for raw in evidence.splitlines():
        line = re.sub(r"^\s*\d+\s*[:|]?\s", "", raw)  # "  123 code" or "123: code"
        if line[:1] in ("+", "-"):
            line = line[1:]  # a diff marker
        line = _norm(line)
        if len(line) >= 6 and line not in ("...", "…"):
            out.append(line)
    return out


def verify_finding(repo: Path, finding: Finding, diff_text: str = "") -> str:
    """Return "valid", "file_not_found", "line_out_of_range", "quote_elsewhere" or "quote_not_found"."""
    path = Path(repo) / finding.file
    if not path.is_file():
        return "file_not_found"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not 1 <= finding.line <= len(lines):
        return "line_out_of_range"
    quotes = _quote_lines(finding.evidence)
    if not quotes:
        return "valid"  # nothing to check beyond the location
    lo, hi = max(0, finding.line - 1 - NEAR), min(len(lines), finding.line + NEAR)
    near = [_norm(l) for l in lines[lo:hi]]
    if any(q in l or l in q and len(l) >= 6 for q in quotes for l in near):
        return "valid"
    whole = [_norm(l) for l in lines]
    if any(q in l for q in quotes for l in whole):
        return "quote_elsewhere"
    # Removed lines no longer exist in the new file; a quote of one is still honest.
    removed = [_norm(l[1:]) for l in diff_text.splitlines() if l.startswith("-") and not l.startswith("---")]
    if any(q in l for q in quotes for l in removed):
        return "valid"
    return "quote_not_found"


def verify_all(repo: Path, findings: list[Finding], diff_text: str = "") -> list[str]:
    return [verify_finding(repo, f, diff_text) for f in findings]
