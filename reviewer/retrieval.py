"""B1: fixed, deterministic retrieval of repository context for a diff.

The same procedure runs for every change, with no model in the loop:

1. Changed code: for each changed Python file, the whole file if it is short,
   otherwise every function or class that a hunk touches.
2. Usages: for each changed function or method name, ``git grep -w`` across the
   repository; each hit is shown as its enclosing function (or a window around
   it). Source files rank before tests; hits per symbol are capped.
3. Everything is added in that order until the token budget runs out.

Every span that made it into the context is recorded, so the evaluation can ask
whether the evidence a defect needs was retrieved at all (RQ3).
"""

from __future__ import annotations

import ast
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from reviewer.diffs import FileDiff, parse_diff


IMPORT_RE = re.compile(r"^\s*(from\s+\S+\s+)?import\b")


def approx_tokens(text: str) -> int:
    return len(text) // 4 + 1


@dataclass
class Span:
    file: str
    start: int  # 1-based, inclusive
    end: int
    reason: str  # "changed_file" | "changed_def" | "usage:<symbol>"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RetrievalConfig:
    budget_tokens: int = 12000
    whole_file_max_lines: int = 250
    max_hits_per_symbol: int = 6
    max_span_lines: int = 80
    window: int = 12  # lines either side of a hit with no enclosing function


@dataclass
class _Def:
    name: str
    qualname: str
    start: int
    end: int


def _defs(source: str) -> list[_Def]:
    """Every function and class with its line range (decorators included)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out: list[_Def] = []

    def visit(node, prefix: str):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                qual = f"{prefix}{child.name}"
                out.append(_Def(child.name, qual, start, child.end_lineno or child.lineno))
                visit(child, qual + ".")
            else:
                visit(child, prefix)

    visit(tree, "")
    return out


def _innermost(defs: list[_Def], line: int) -> _Def | None:
    best = None
    for d in defs:
        if d.start <= line <= d.end and (best is None or d.end - d.start < best.end - best.start):
            best = d
    return best


def _read_lines(repo: Path, rel: str) -> list[str]:
    try:
        return (repo / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def render_span(repo: Path, span: Span) -> str:
    lines = _read_lines(repo, span.file)
    body = "\n".join(f"{n:>5} {lines[n - 1]}" for n in range(span.start, min(span.end, len(lines)) + 1))
    return f"### {span.file} lines {span.start}-{span.end} ({span.reason})\n{body}"


def _changed_symbols(repo: Path, fd: FileDiff, cfg: RetrievalConfig) -> tuple[list[Span], list[str]]:
    """Spans for the changed code in one file, plus the function names it changed."""
    if not fd.new_path or not fd.new_path.endswith(".py"):
        return [], []
    lines = _read_lines(repo, fd.new_path)
    if not lines:
        return [], []
    defs = _defs("\n".join(lines))
    touched: list[_Def] = []
    for lo, hi in fd.hunk_ranges:
        for line in range(lo, hi + 1):
            d = _innermost(defs, line)
            if d is not None and d not in touched:
                touched.append(d)
    # A changed method's class is not a "symbol"; the method name is.
    names = []
    for d in touched:
        if d.name not in names:
            names.append(d.name)
    if len(lines) <= cfg.whole_file_max_lines:
        return [Span(fd.new_path, 1, len(lines), "changed_file")], names
    spans = []
    for d in touched:
        spans.append(Span(fd.new_path, d.start, d.end, f"changed_def:{d.qualname}"))
    if not touched:  # module-level change: a window around each hunk
        for lo, hi in fd.hunk_ranges:
            spans.append(Span(fd.new_path, max(1, lo - 15), min(len(lines), hi + 15), "changed_lines"))
    return spans, names


def _git_grep(repo: Path, word: str) -> list[tuple[str, int]]:
    proc = subprocess.run(
        ["git", "grep", "-n", "-w", "--untracked", "-e", word, "--", "*.py"],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    hits = []
    for line in proc.stdout.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[1].isdigit():
            if IMPORT_RE.match(parts[2]):
                continue  # an import says nothing about how the symbol is used
            hits.append((parts[0], int(parts[1])))
    return hits


def _is_test(path: str) -> bool:
    parts = path.split("/")
    return any(p in ("test", "tests") for p in parts[:-1]) or parts[-1].startswith("test_")


def _rank_hits(hits: list[tuple[str, int]], changed: set[str]) -> list[tuple[str, int]]:
    """Spread hits across files: other source modules first, then the changed files, then tests.

    Within that order, take one hit per file in turn (round-robin), so a symbol
    used many times in one module cannot crowd out its callers elsewhere.
    """
    by_file: dict[str, list[int]] = {}
    for rel, line in sorted(hits):
        by_file.setdefault(rel, []).append(line)
    files = sorted(by_file, key=lambda f: (_is_test(f), f in changed, f))
    ranked: list[tuple[str, int]] = []
    for tier in (False, True):  # source files, then tests
        tier_files = [f for f in files if _is_test(f) == tier]
        depth = 0
        while any(depth < len(by_file[f]) for f in tier_files):
            ranked += [(f, by_file[f][depth]) for f in tier_files if depth < len(by_file[f])]
            depth += 1
    return ranked


def _usage_spans(repo: Path, symbol: str, exclude: list[Span], cfg: RetrievalConfig) -> list[Span]:
    changed = {s.file for s in exclude if s.reason.startswith("changed")}
    hits = _rank_hits(_git_grep(repo, symbol), changed)
    spans: list[Span] = []
    def_cache: dict[str, list[_Def]] = {}
    for rel, line in hits:
        if any(s.file == rel and s.start <= line <= s.end for s in exclude + spans):
            continue  # already shown (the definition itself, or an earlier hit)
        if rel not in def_cache:
            def_cache[rel] = _defs("\n".join(_read_lines(repo, rel)))
        enclosing = _innermost(def_cache[rel], line)
        if enclosing is not None and enclosing.name == symbol and enclosing.start == line:
            continue  # this hit is a definition of the symbol, not a usage
        if enclosing is not None and enclosing.end - enclosing.start + 1 <= cfg.max_span_lines:
            span = Span(rel, enclosing.start, enclosing.end, f"usage:{symbol}")
        else:
            n = len(_read_lines(repo, rel))
            lo = max(1, line - cfg.window)
            if enclosing is not None:
                lo = max(lo, enclosing.start)
            span = Span(rel, lo, min(n, line + cfg.window), f"usage:{symbol}")
        spans.append(span)
        if len(spans) >= cfg.max_hits_per_symbol:
            break
    return spans


def retrieve_context(repo: Path, diff_text: str, cfg: RetrievalConfig | None = None) -> tuple[str, list[Span]]:
    """Return (context text, spans included) for a diff, within the token budget."""
    cfg = cfg or RetrievalConfig()
    repo = Path(repo)
    candidates: list[Span] = []
    symbols: list[str] = []
    for fd in parse_diff(diff_text):
        spans, names = _changed_symbols(repo, fd, cfg)
        candidates.extend(spans)
        symbols.extend(n for n in names if n not in symbols)
    changed = list(candidates)
    for symbol in symbols:
        if symbol.startswith("__") and symbol.endswith("__"):
            continue  # dunder names match everywhere
        candidates.extend(_usage_spans(repo, symbol, changed + candidates, cfg))

    included: list[Span] = []
    parts: list[str] = []
    used = 0
    for span in candidates:
        text = render_span(repo, span)
        cost = approx_tokens(text)
        if used + cost > cfg.budget_tokens:
            if span.reason.startswith("changed") and span.end - span.start > cfg.max_span_lines:
                # Too big to fit whole: keep the head of the changed code.
                span = Span(span.file, span.start, span.start + cfg.max_span_lines - 1, span.reason + ":truncated")
                text = render_span(repo, span)
                cost = approx_tokens(text)
                if used + cost > cfg.budget_tokens:
                    continue
            else:
                continue
        included.append(span)
        parts.append(text)
        used += cost
    return "\n\n".join(parts), included
