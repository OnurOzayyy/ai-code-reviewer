"""Build the benchmark: turn each merge-request spec below into a real patch and a label file.

    uv run python -m bench.build_cases

For each spec it checks out the pinned commit in a scratch worktree, applies
the text edits (each `old` must occur exactly once), and writes

    bench/cases/<id>/change.diff   the merge request's diff (`git diff`)
    bench/cases/<id>/case.json     title, description, labels, locations

Locations are given as anchors (a line of code that must occur exactly once in
the file after the change) and resolved to line numbers here, so the labels
always match the patch. Whether each case behaves as labeled is checked
separately by `bench.validate`, which runs the repository's test suite.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from bench.repos import REPOS, ensure_repo

ROOT = Path(__file__).resolve().parent
CASES_DIR = ROOT / "cases"
SCRATCH = ROOT.parent / "workdir" / "scratch"

U, F, S, V, E = (
    "src/marshmallow/utils.py",
    "src/marshmallow/fields.py",
    "src/marshmallow/schema.py",
    "src/marshmallow/validate.py",
    "src/marshmallow/error_store.py",
)
REG = "src/marshmallow/class_registry.py"


def loc(file, anchor, before=3, after=3, why=""):
    return {"file": file, "anchor": anchor, "before": before, "after": after, "why": why}


SPECS = [
    # ------------------------------------------------------------------ defects
    {
        "id": "mm-d01",
        "kind": "defect",
        "context_needed": "cross_file",
        "category": "helper contract change breaks callers",
        "title": "Treat mappings as collections in is_collection",
        "description": (
            "is_collection() special-cased Mapping and returned False for dicts, even though dicts "
            "are iterable collections. This removes the special case (and the now-unused import) "
            "and updates the unit test."
        ),
        "edits": [
            (U, "from collections.abc import Mapping, Sequence", "from collections.abc import Sequence"),
            (
                U,
                '    """Return True if ``obj`` is a collection type, e.g list, tuple, queryset."""\n'
                "    return is_iterable_but_not_string(obj) and not isinstance(obj, Mapping)",
                '    """Return True if ``obj`` is a collection type, e.g list, tuple, queryset, dict."""\n'
                "    return is_iterable_but_not_string(obj)",
            ),
            (
                "tests/test_utils.py",
                '    assert utils.is_collection({"foo": "bar"}) is False',
                '    assert utils.is_collection({"foo": "bar"}) is True',
            ),
        ],
        "defect": {
            "summary": (
                "fields.List and Nested(many=True) use is_collection to reject non-list input. "
                "A dict now passes the check, so List deserializes a dict by iterating over its keys "
                "instead of raising 'Not a valid list.', and Nested(many=True) accepts a dict."
            ),
            "locations": [loc(U, "    return is_iterable_but_not_string(obj)", 2, 1)],
        },
        "evidence": [
            loc(F, "        if not utils.is_collection(value):", 1, 2, "List._deserialize rejects non-collections"),
            loc(F, "        if many and not utils.is_collection(value):", 2, 1, "Nested._test_collection"),
        ],
    },
    {
        "id": "mm-d02",
        "kind": "defect",
        "context_needed": "same_file",
        "category": "removed behavior other code depends on",
        "title": "Register schemas under their class name only",
        "description": (
            "The class registry stored every schema twice: under its class name and under its "
            "module-qualified path. Nested fields refer to schemas by class name, so the second "
            "entry is redundant. This removes it to keep the registry small."
        ),
        "edits": [
            (REG, "#   <module_path_to_class>: <list of class objects>\n", ""),
            (
                REG,
                '    """Add a class to the registry of serializer classes. When a class is\n'
                "    registered, an entry for both its classname and its full, module-qualified\n"
                "    path are added to the registry.\n",
                '    """Add a class to the registry of serializer classes under its class name.\n',
            ),
            (REG, "        #   'path.to.MyClass': [path.to.MyClass],\n", ""),
            (REG, "    # Full module path to the class\n    # e.g. user.schemas.UserSchema\n    fullpath = f\"{module}.{classname}\"\n", ""),
            (
                REG,
                "\n    # Also register the full path\n"
                "    if fullpath not in _registry:\n"
                "        _registry.setdefault(fullpath, []).append(cls)\n"
                "    else:\n"
                "        # If fullpath does exist, replace existing entry\n"
                "        _registry[fullpath] = [cls]\n",
                "",
            ),
        ],
        "defect": {
            "summary": (
                "Schemas are no longer registered under their module-qualified path. When two schemas "
                "share a class name, get_class raises and tells the user to use the full, "
                "module-qualified path, which no longer resolves; Nested('pkg.module.Schema') breaks."
            ),
            "locations": [loc(REG, "    elif classname not in _registry:", 6, 2)],
        },
        "evidence": [
            loc(REG, '            "module-qualified path."', 4, 1, "get_class tells users to use the full path"),
            loc(F, "                    schema_class = class_registry.get_class(nested, all=False)", 2, 1, "Nested resolves string names"),
        ],
    },
    {
        "id": "mm-d03",
        "kind": "defect",
        "context_needed": "same_file",
        "category": "sentinel / None confusion",
        "title": "Simplify the error path in _call_and_store",
        "description": (
            "ValidationError.valid_data already defaults to None, so the `or missing` fallback in "
            "Schema._call_and_store is unnecessary. Return valid_data directly."
        ),
        "edits": [(S, "            return error.valid_data or missing", "            return error.valid_data")],
        "defect": {
            "summary": (
                "For a field that fails validation, _call_and_store now returns None instead of the "
                "missing sentinel. Schema._deserialize only skips values that are `missing`, so every "
                "invalid field is stored as None in the deserialized data (ValidationError.valid_data)."
            ),
            "locations": [loc(S, "            return error.valid_data", 3, 1)],
        },
        "evidence": [loc(S, "                if value is not missing:", 1, 2, "_deserialize skips only `missing`")],
    },
    {
        "id": "mm-d04",
        "kind": "defect",
        "context_needed": "local",
        "category": "logic error in refactor",
        "title": "Range: move bound checks into helper methods",
        "description": (
            "Readability refactor of validate.Range.__call__: the inclusive/exclusive comparisons "
            "move into _below_min and _above_max. No behavior change intended."
        ),
        "edits": [
            (
                V,
                "    def __call__(self, value: _T) -> _T:\n"
                "        if self.min is not None and (\n"
                "            value < self.min if self.min_inclusive else value <= self.min\n"
                "        ):\n",
                "    def _below_min(self, value: _T) -> bool:\n"
                "        if self.min is None:\n"
                "            return False\n"
                "        return value < self.min if self.min_inclusive else value <= self.min\n"
                "\n"
                "    def _above_max(self, value: _T) -> bool:\n"
                "        if self.max is None:\n"
                "            return False\n"
                "        return value >= self.max if self.max_inclusive else value > self.max\n"
                "\n"
                "    def __call__(self, value: _T) -> _T:\n"
                "        if self._below_min(value):\n",
            ),
            (
                V,
                "        if self.max is not None and (\n"
                "            value > self.max if self.max_inclusive else value >= self.max\n"
                "        ):\n",
                "        if self._above_max(value):\n",
            ),
        ],
        "defect": {
            "summary": (
                "_above_max swaps the inclusive and exclusive comparisons: with the default "
                "max_inclusive=True a value equal to max is rejected, and with max_inclusive=False it "
                "is accepted."
            ),
            "locations": [loc(V, "        return value >= self.max if self.max_inclusive else value > self.max", 3, 1)],
        },
        "evidence": [],
    },
    {
        "id": "mm-d05",
        "kind": "defect",
        "context_needed": "local",
        "category": "removed validation",
        "title": "Drop redundant boolean check in from_timestamp",
        "description": (
            "float() already raises for input that is not a number, so the explicit True/False check "
            "at the top of utils.from_timestamp is redundant."
        ),
        "edits": [
            (
                U,
                "def from_timestamp(value: typing.Any) -> dt.datetime:\n"
                "    if value is True or value is False:\n"
                '        raise ValueError("Not a valid POSIX timestamp")\n'
                "    value = float(value)\n",
                "def from_timestamp(value: typing.Any) -> dt.datetime:\n    value = float(value)\n",
            )
        ],
        "defect": {
            "summary": (
                "float(True) is 1.0 and float(False) is 0.0, so booleans are now accepted as POSIX "
                "timestamps: DateTime(format='timestamp') deserializes True as 1970-01-01 00:00:01 "
                "instead of raising 'Not a valid datetime.'"
            ),
            "locations": [loc(U, "def from_timestamp(value: typing.Any) -> dt.datetime:", 0, 3)],
        },
        "evidence": [],
    },
    {
        "id": "mm-d06",
        "kind": "defect",
        "context_needed": "cross_file",
        "category": "sentinel / None confusion",
        "title": "Field.serialize: let _serialize handle missing values",
        "description": (
            "Field.serialize returned early when the attribute was missing and there was no "
            "dump_default, duplicating the empty-value handling that each field's _serialize "
            "already does. Remove the early return so the field type decides."
        ),
        "edits": [
            (
                F,
                "                value = default() if callable(default) else default\n"
                "            if value is missing_:\n"
                "                return value\n",
                "                value = default() if callable(default) else default\n",
            )
        ],
        "defect": {
            "summary": (
                "A missing attribute is now passed to the field's _serialize. Field types handle None, "
                "not the missing sentinel: String turns it into the text '<marshmallow.missing>' and "
                "numeric fields raise. Schema._serialize only drops values that are `missing`, so "
                "absent attributes now appear in dump() output or crash it."
            ),
            "locations": [loc(F, "                value = default() if callable(default) else default", 3, 2)],
        },
        "evidence": [
            loc(S, "            if value is missing:", 1, 1, "Schema._serialize drops only `missing`"),
            loc(F, "        return utils.ensure_text_type(value)", 3, 0, "String._serialize handles None, not missing"),
        ],
    },
    {
        "id": "mm-d07",
        "kind": "defect",
        "context_needed": "cross_file",
        "category": "data-shape contract change",
        "title": "ErrorStore: wrap by index before the field-name check",
        "description": (
            "Reorder ErrorStore.store_error so the index wrapping happens before the field/schema "
            "decision. Small cleanup; no behavior change intended."
        ),
        "edits": [
            (
                E,
                "        if field_name != SCHEMA or not isinstance(messages, dict):\n"
                "            messages = {field_name: messages}\n"
                "        if index is not None:\n"
                "            messages = {index: messages}\n",
                "        if index is not None:\n"
                "            messages = {index: messages}\n"
                "        if field_name != SCHEMA or not isinstance(messages, dict):\n"
                "            messages = {field_name: messages}\n",
            )
        ],
        "defect": {
            "summary": (
                "Errors for collections were keyed {index: {field: messages}}; they are now "
                "{field: {index: messages}}, and schema-level errors for an item are merged into the "
                "top level instead of under '_schema'. Every caller and user that reads "
                "errors[index][field] (e.g. load(many=True)) gets the wrong shape."
            ),
            "locations": [loc(E, "            messages = {index: messages}", 2, 3)],
        },
        "evidence": [
            loc("tests/test_schema.py", '        assert "email" in errors[1]', 2, 0, "errors for many=True are keyed by index first"),
        ],
    },
    {
        "id": "mm-d08",
        "kind": "defect",
        "context_needed": "same_file",
        "category": "narrowed exception handling",
        "title": "get_value: stop swallowing TypeError and AttributeError",
        "description": (
            "_get_value_for_key caught TypeError and AttributeError around obj[key], which can hide "
            "real bugs in custom __getitem__ implementations. Narrow the except clause to the lookup "
            "errors (KeyError, IndexError)."
        ),
        "edits": [(U, "    except (KeyError, IndexError, TypeError, AttributeError):", "    except (KeyError, IndexError):")],
        "defect": {
            "summary": (
                "Objects that support [] but not string keys (namedtuples, tuples, lists) raise "
                "TypeError for obj['name']. That used to fall back to getattr; it now propagates, so "
                "dumping a namedtuple or similar object with a Schema crashes."
            ),
            "locations": [loc(U, "    except (KeyError, IndexError):", 3, 1)],
        },
        "evidence": [
            loc(U, "    `x.i` if an exception is raised.", 2, 1, "get_value documents the fallback on any exception"),
        ],
    },
    # -------------------------------------------------------------- clean changes
    {
        "id": "mm-c01",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "Use operator.itemgetter in pluck",
        "description": "Small cleanup: utils.pluck uses operator.itemgetter instead of a comprehension.",
        "edits": [
            (U, "import inspect\n", "import inspect\nimport operator\n"),
            (U, "    return [d[key] for d in dictlist]", "    return list(map(operator.itemgetter(key), dictlist))"),
        ],
    },
    {
        "id": "mm-c02",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "get_class: reuse the looked-up list",
        "description": "get_class already holds the registry entry in `classes`; use it instead of indexing the registry again.",
        "edits": [
            (REG, "            return _registry[classname]\n        raise RegistryError(", "            return classes\n        raise RegistryError("),
            (REG, "    return _registry[classname][0]", "    return classes[0]"),
        ],
    },
    {
        "id": "mm-c03",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "Range: compute the comparison words once",
        "description": "Range.__init__ chose the 'greater than (or equal to)' wording twice; compute min_op and max_op once and reuse them.",
        "edits": [
            (
                V,
                "        self.message_min = self.message_min.format(\n"
                "            min_op=self.message_gte if self.min_inclusive else self.message_gt\n"
                "        )\n"
                "        self.message_max = self.message_max.format(\n"
                "            max_op=self.message_lte if self.max_inclusive else self.message_lt\n"
                "        )\n"
                "        self.message_all = self.message_all.format(\n"
                "            min_op=self.message_gte if self.min_inclusive else self.message_gt,\n"
                "            max_op=self.message_lte if self.max_inclusive else self.message_lt,\n"
                "        )\n",
                "        min_op = self.message_gte if self.min_inclusive else self.message_gt\n"
                "        max_op = self.message_lte if self.max_inclusive else self.message_lt\n"
                "        self.message_min = self.message_min.format(min_op=min_op)\n"
                "        self.message_max = self.message_max.format(max_op=max_op)\n"
                "        self.message_all = self.message_all.format(min_op=min_op, max_op=max_op)\n",
            )
        ],
    },
    {
        "id": "mm-c04",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "Simplify is_aware",
        "description": "datetime.utcoffset() already returns None for naive datetimes and asks tzinfo otherwise, so is_aware can call it directly.",
        "edits": [
            (
                U,
                "# https://stackoverflow.com/a/27596917\n"
                "def is_aware(datetime: dt.datetime) -> bool:\n"
                "    return (\n"
                "        datetime.tzinfo is not None and datetime.tzinfo.utcoffset(datetime) is not None\n"
                "    )\n",
                "def is_aware(datetime: dt.datetime) -> bool:\n"
                '    """Return True if ``datetime`` is timezone-aware."""\n'
                "    return datetime.utcoffset() is not None\n",
            )
        ],
    },
    {
        "id": "mm-c05",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "ensure_text_type: return the decoded text directly",
        "description": "bytes.decode already returns str, so return it instead of reassigning and calling str() again.",
        "edits": [
            (
                U,
                "    if isinstance(val, bytes):\n        val = val.decode(\"utf-8\")\n    return str(val)",
                "    if isinstance(val, bytes):\n        return val.decode(\"utf-8\")\n    return str(val)",
            )
        ],
    },
    {
        "id": "mm-c06",
        "kind": "clean",
        "context_needed": "local",
        "category": "refactor",
        "title": "from_timestamp_ms: convert in one expression",
        "description": "Fold the float conversion into the call to from_timestamp. The boolean check stays first.",
        "edits": [
            (
                U,
                "    value = float(value)\n    return from_timestamp(value / 1000)",
                "    return from_timestamp(float(value) / 1000)",
            )
        ],
    },
]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _resolve(worktree: Path, spec_loc: dict) -> dict:
    lines = (worktree / spec_loc["file"]).read_text(encoding="utf-8").splitlines()
    hits = [i + 1 for i, line in enumerate(lines) if line == spec_loc["anchor"]]
    if len(hits) != 1:
        raise SystemExit(f"anchor must match exactly one line in {spec_loc['file']}, got {len(hits)}: {spec_loc['anchor']!r}")
    n = hits[0]
    out = {"file": spec_loc["file"], "line": n, "start": max(1, n - spec_loc["before"]), "end": min(len(lines), n + spec_loc["after"])}
    if spec_loc.get("why"):
        out["why"] = spec_loc["why"]
    return out


def build_case(spec: dict, repo_name: str = "marshmallow") -> Path:
    repo = REPOS[repo_name]
    base = ensure_repo(repo_name)
    worktree = SCRATCH / spec["id"]
    if worktree.exists():
        _git(base, "worktree", "remove", "--force", str(worktree))
        shutil.rmtree(worktree, ignore_errors=True)
    _git(base, "worktree", "prune")
    worktree.parent.mkdir(parents=True, exist_ok=True)
    _git(base, "worktree", "add", "--detach", str(worktree), repo["commit"])
    try:
        for rel, old, new in spec["edits"]:
            path = worktree / rel
            text = path.read_text(encoding="utf-8")
            count = text.count(old)
            if count != 1:
                raise SystemExit(f"{spec['id']}: edit target occurs {count} times in {rel}: {old[:60]!r}")
            path.write_text(text.replace(old, new), encoding="utf-8")
        diff = _git(worktree, "diff")
        case = {
            "id": spec["id"],
            "repo": repo_name,
            "commit": repo["commit"],
            "kind": spec["kind"],
            "context_needed": spec["context_needed"],
            "category": spec["category"],
            "title": spec["title"],
            "description": spec["description"],
            "changed_files": sorted({rel for rel, _, _ in spec["edits"]}),
        }
        if spec["kind"] == "defect":
            case["defect"] = {
                "summary": spec["defect"]["summary"],
                "locations": [_resolve(worktree, l) for l in spec["defect"]["locations"]],
            }
            # A finding that cites the broken caller also counts as a detection.
            case["evidence"] = [_resolve(worktree, l) for l in spec.get("evidence", [])]
        out = CASES_DIR / spec["id"]
        out.mkdir(parents=True, exist_ok=True)
        (out / "change.diff").write_text(diff, encoding="utf-8")
        (out / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
        return out
    finally:
        _git(base, "worktree", "remove", "--force", str(worktree))


def main() -> None:
    for spec in SPECS:
        out = build_case(spec)
        print(f"built {out.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
