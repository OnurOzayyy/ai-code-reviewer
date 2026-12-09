"""Would a code graph have reached the evidence? LocAgent's traversal on every defect case.

LocAgent (Chen et al., 2025) localizes code by walking a dependency graph of a
repository. This script builds that graph for each defect case's post-change
checkout with LocAgent's own `build_graph`, starts from the functions the diff
touches, and runs its `traverse_tree_structure` over `invokes` edges in both
directions (callees and callers). It reports whether the reached entities cover
a labeled evidence span, and how much code they hold, next to B1's fixed
retrieval and the agents' reads from the final run. No model is called.

LocAgent is not a dependency of this project. Point the script at a checkout of
it and run it with a Python that has networkx (LocAgent's requirements):

    path/to/python -m evaluation.locagent_reach --locagent ../paper-video/LocAgent \\
        --run results/final-2026-12-08

`build_graph` adds edges in set order, which depends on the hash seed, so each
seed runs in its own process with a fixed PYTHONHASHSEED.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.cases_io import load_cases, read_diff  # noqa: E402
from bench.repos import checkout_case  # noqa: E402
from reviewer.diffs import parse_diff  # noqa: E402

PREFIX = "src/"  # the graph is built on <checkout>/src, so its paths drop this


def _entity_spans(graph, node: str) -> list[tuple[int, int]]:
    """Lines a reached entity contributes: a function's own lines; a class's lines outside its methods."""
    data = graph.nodes[node]
    lo, hi = data["start_line"], data["end_line"]
    if data["type"] == "function":
        return [(lo, hi)]
    methods = sorted((graph.nodes[m]["start_line"], graph.nodes[m]["end_line"])
                     for m in graph.nodes if m.startswith(node + ".") and graph.nodes[m].get("type") == "function")
    spans, cur = [], lo
    for mlo, mhi in methods:
        if mlo > cur:
            spans.append((cur, mlo - 1))
        cur = max(cur, mhi + 1)
    if cur <= hi:
        spans.append((cur, hi))
    return spans


def _start_nodes(graph, diff_text: str) -> list[str]:
    """The innermost function or class around each changed line of a source file."""
    starts: list[str] = []
    for fd in parse_diff(diff_text):
        if not fd.new_path or not fd.new_path.startswith(PREFIX) or not fd.new_path.endswith(".py"):
            continue
        rel = fd.new_path[len(PREFIX):]
        defs = [(n, d["start_line"], d["end_line"]) for n, d in graph.nodes(data=True)
                if n.startswith(rel + ":") and d.get("type") in ("function", "class")]
        for lo, hi in fd.hunk_ranges:
            for line in range(lo, hi + 1):
                around = [(e - s, n) for n, s, e in defs if s <= line <= e]
                if around:
                    node = min(around)[1]
                    if node not in starts:
                        starts.append(node)
    return starts


def _reach_one(locagent: Path, hops: int) -> dict:
    """Run in a child process with a fixed PYTHONHASHSEED."""
    sys.path.insert(0, str(locagent))
    from dependency_graph.build_graph import build_graph
    from dependency_graph.traverse_graph import traverse_tree_structure

    out = {}
    for case in load_cases():
        if case["kind"] != "defect":
            continue
        repo = checkout_case(case, Path(case["diff_path"]))
        graph = build_graph(str(repo / "src"))
        starts = _start_nodes(graph, read_diff(case))
        reached: set[str] = set(starts)
        for start in starts:
            tree = traverse_tree_structure(graph, start, direction="both", hops=hops, edge_type_filter=["invokes"])
            for line in tree.splitlines()[1:]:
                reached.add(line.split("── ")[-1].strip())
        reached = {n for n in reached if n in graph.nodes and graph.nodes[n].get("type") in ("function", "class")}
        spans = {n: _entity_spans(graph, n) for n in reached}
        n_lines = sum(hi - lo + 1 for s in spans.values() for lo, hi in s)
        evidence = case.get("evidence", [])
        covered = []
        for ev in evidence:
            rel = ev["file"][len(PREFIX):] if ev["file"].startswith(PREFIX) else None
            hit = rel is not None and any(n.startswith(rel + ":") and any(lo <= ev["end"] and ev["start"] <= hi for lo, hi in s)
                                          for n, s in spans.items())
            covered.append(hit)
        out[case["id"]] = {
            "context_needed": case["context_needed"], "starts": starts, "n_entities": len(reached),
            "n_lines": n_lines, "evidence_spans": len(evidence), "evidence_covered": covered,
            "evidence_reached": any(covered) if evidence else None,
        }
    return out


def _agent_reach(run: Path) -> dict:
    """Evidence in context per case and config in the final run, from the graded rows."""
    from evaluation.grade import grade_row
    cases = {c["id"]: c for c in load_cases()}
    per: dict = {}
    for line in (run / "results.jsonl").read_text().splitlines():
        row = json.loads(line)
        case = cases[row["case_id"]]
        if case["kind"] != "defect" or row["config"] == "b0":
            continue
        g = grade_row(row, case)
        if g.get("evidence_in_context") is None:
            continue
        per.setdefault(row["case_id"], {}).setdefault(row["config"], []).append(bool(g["evidence_in_context"]))
    return per


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--locagent", type=Path, required=True)
    ap.add_argument("--run", type=Path, default=ROOT / "results" / "final-2026-12-08")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--hops", type=int, default=2)
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.child:
        print(json.dumps(_reach_one(args.locagent.resolve(), args.hops)))
        return

    runs = []
    for seed in range(args.seeds):
        env = dict(os.environ, PYTHONHASHSEED=str(seed))
        proc = subprocess.run([sys.executable, "-m", "evaluation.locagent_reach", "--locagent", str(args.locagent),
                               "--hops", str(args.hops), "--child"],
                              cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        runs.append(json.loads(proc.stdout.strip().splitlines()[-1]))

    agents = _agent_reach(args.run)
    report = {"hops": args.hops, "seeds": args.seeds, "cases": {}}
    for case_id, first in runs[0].items():
        reached = [r[case_id]["evidence_reached"] for r in runs]
        lines = [r[case_id]["n_lines"] for r in runs]
        report["cases"][case_id] = {
            **{k: first[k] for k in ("context_needed", "starts", "evidence_spans")},
            "graph_evidence_reached": reached, "graph_lines": [min(lines), max(lines)],
            "graph_entities": [min(r[case_id]["n_entities"] for r in runs), max(r[case_id]["n_entities"] for r in runs)],
            "configs": {cfg: f"{sum(v)}/{len(v)}" for cfg, v in agents.get(case_id, {}).items()},
        }
    out = args.run / "locagent_reach.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{'case':8} {'ctx':11} {'graph reached':14} {'graph lines':12} configs")
    for case_id, c in report["cases"].items():
        g = c["graph_evidence_reached"]
        print(f"{case_id:8} {c['context_needed']:11} {str(sum(bool(x) for x in g)) + '/' + str(len(g)) if g[0] is not None else '-':14} "
              f"{c['graph_lines'][0]}-{c['graph_lines'][1]:<8} {c['configs']}")
    print("wrote", out)


if __name__ == "__main__":
    main()
