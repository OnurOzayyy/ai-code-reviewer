"""Parse a unified diff (``git diff`` output) into files, hunks and changed lines."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class FileDiff:
    old_path: str | None  # None for an added file
    new_path: str | None  # None for a deleted file
    added_lines: list[int] = field(default_factory=list)  # line numbers in the new file
    removed_lines: list[int] = field(default_factory=list)  # line numbers in the old file
    # New-file line ranges touched by each hunk (a pure deletion maps to the
    # line after it), used to find the functions a change sits in.
    hunk_ranges: list[tuple[int, int]] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""


def _strip_prefix(path: str) -> str | None:
    path = path.strip()
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def parse_diff(text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    old_line = new_line = 0
    hunk_start = hunk_last = None
    in_hunk = False

    def close_hunk():
        nonlocal hunk_start, hunk_last
        if current is not None and hunk_start is not None:
            current.hunk_ranges.append((hunk_start, hunk_last if hunk_last is not None else hunk_start))
        hunk_start = hunk_last = None

    for line in text.splitlines():
        if line.startswith("diff --git "):
            close_hunk()
            current = FileDiff(old_path=None, new_path=None)
            files.append(current)
            in_hunk = False
            parts = line.split(" ")
            if len(parts) >= 4:
                current.old_path = _strip_prefix(parts[2])
                current.new_path = _strip_prefix(parts[3])
            continue
        if current is None:
            continue
        if line.startswith("--- ") and not in_hunk:
            current.old_path = _strip_prefix(line[4:])
            continue
        if line.startswith("+++ ") and not in_hunk:
            current.new_path = _strip_prefix(line[4:])
            continue
        m = HUNK_RE.match(line)
        if m:
            close_hunk()
            in_hunk = True
            old_line = int(m.group(1))
            new_line = int(m.group(3))
            continue
        if not in_hunk:
            continue
        if line.startswith("+"):
            current.added_lines.append(new_line)
            hunk_start = new_line if hunk_start is None else hunk_start
            hunk_last = new_line
            new_line += 1
        elif line.startswith("-"):
            current.removed_lines.append(old_line)
            hunk_start = new_line if hunk_start is None else hunk_start
            hunk_last = new_line if hunk_last is None else hunk_last
            old_line += 1
        elif line.startswith("\\"):
            continue  # "\ No newline at end of file"
        else:
            old_line += 1
            new_line += 1
    close_hunk()
    return files


def changed_files(text: str) -> list[str]:
    return [f.path for f in parse_diff(text)]
