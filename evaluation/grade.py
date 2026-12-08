"""Grade a run against the labels and write metrics.

    uv run python -m evaluation.grade runs/<run_id>          # writes report.md and metrics.json there

Matching is code-based. A finding *detects* a defect when it names the defect's
file and a line inside one of its labeled locations or evidence locations
(the change site or the caller it breaks), with a tolerance of TOL lines. A
case is detected when at least one finding detects it. The match is by location
only; `report.md` lists every matched finding so the explanation can be checked
by hand (or later by an LLM judge).

Metrics, per configuration (mean over seeds, and min-max across seeds):
  * detection rate over defect cases, overall and by context_needed
  * all-seeds detection (pass^k-style: detected in every seed)
  * false-alarm rate on clean cases (any finding; and high/medium only)
  * findings per case and unmatched findings on defect cases (noise)
  * citation validity from reviewer.verify (hallucinated locations or quotes)
  * evidence retrieved (B1): did the context contain a labeled evidence span?
  * tokens, cost and latency per review
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from bench.cases_io import load_cases

TOL = 3


def _hits(finding: dict, case: dict) -> bool:
    targets = case.get("defect", {}).get("locations", []) + case.get("evidence", [])
    for t in targets:
        if finding["file"] == t["file"] and t["start"] - TOL <= finding["line"] <= t["end"] + TOL:
            return True
    return False


def _overlaps(span: dict, target: dict) -> bool:
    return span["file"] == target["file"] and span["start"] <= target["line"] <= span["end"]


def grade_row(row: dict, case: dict, *, verified_only: bool = False) -> dict:
    findings = row.get("findings", [])
    statuses = row.get("verification", []) or ["valid"] * len(findings)
    if verified_only:
        findings = [f for f, s in zip(findings, statuses) if s == "valid"]
    serious = [f for f in findings if f.get("severity") in ("high", "medium")]
    out = {
        "n_findings": len(findings),
        "invalid_citations": sum(1 for s in statuses if s != "valid"),
        "n_raw": len(row.get("findings", [])),
    }
    if case["kind"] == "defect":
        matched = [f for f in findings if _hits(f, case)]
        out["detected"] = bool(matched)
        out["unmatched"] = len(findings) - len(matched)
        out["matched_titles"] = [f["title"] for f in matched]
        evidence = case.get("defect", {}).get("locations", []) + case.get("evidence", [])
        spans = row.get("context_spans") or []
        # Evidence beyond the changed code itself: the labeled caller/contract spans.
        extra = case.get("evidence", [])
        out["evidence_in_context"] = (any(_overlaps(s, t) for s in spans for t in extra) if extra else None) if row["config"] != "b0" else None
        out["n_targets"] = len(evidence)
    else:
        out["false_alarm"] = bool(findings)
        out["false_alarm_serious"] = bool(serious)
    return out


def _fmt(values: list[float], pct: bool = True) -> str:
    if not values:
        return "-"
    mean = statistics.mean(values)
    lo, hi = min(values), max(values)
    if pct:
        return f"{100 * mean:.0f}%" + (f" ({100 * lo:.0f}-{100 * hi:.0f})" if hi != lo else "")
    return f"{mean:.2f}" + (f" ({lo:.2f}-{hi:.2f})" if hi != lo else "")


def summarize(rows: list[dict], cases: dict[str, dict], *, verified_only: bool = False) -> dict:
    by_cfg_seed = defaultdict(list)
    for row in rows:
        if row["case_id"] in cases:
            by_cfg_seed[(row["config"], row["seed"])].append(row)
    configs = sorted({c for c, _ in by_cfg_seed})
    summary = {}
    for cfg in configs:
        seeds = sorted(s for c, s in by_cfg_seed if c == cfg)
        per_seed = defaultdict(list)
        detected_by_case = defaultdict(list)
        for seed in seeds:
            g = [(r, cases[r["case_id"]], grade_row(r, cases[r["case_id"]], verified_only=verified_only)) for r in by_cfg_seed[(cfg, seed)]]
            defects = [(r, c, x) for r, c, x in g if c["kind"] == "defect"]
            cleans = [(r, c, x) for r, c, x in g if c["kind"] == "clean"]
            for r, c, x in defects:
                detected_by_case[c["id"]].append(x["detected"])
            def rate(items, key):
                return sum(1 for *_, x in items if x[key]) / len(items) if items else None
            per_seed["detection"].append(rate(defects, "detected"))
            for ctx in ("local", "same_file", "cross_file"):
                sub = [t for t in defects if t[1]["context_needed"] == ctx]
                if sub:
                    per_seed[f"detection_{ctx}"].append(rate(sub, "detected"))
            if cleans:
                per_seed["false_alarm"].append(rate(cleans, "false_alarm"))
                per_seed["false_alarm_serious"].append(rate(cleans, "false_alarm_serious"))
            n = len(g) or 1
            per_seed["findings_per_case"].append(sum(x["n_findings"] for *_, x in g) / n)
            per_seed["unmatched_per_defect_case"].append(sum(x["unmatched"] for *_, x in defects) / (len(defects) or 1))
            raw = sum(x["n_raw"] for *_, x in g)
            per_seed["invalid_citation_rate"].append(sum(x["invalid_citations"] for *_, x in g) / raw if raw else 0.0)
            ev = [x["evidence_in_context"] for *_, x in defects if x["evidence_in_context"] is not None]
            if ev:
                per_seed["evidence_in_context"].append(sum(ev) / len(ev))
            rs = [r for r, *_ in g]
            per_seed["input_tokens"].append(statistics.mean(r.get("input_tokens", 0) for r in rs))
            per_seed["output_tokens"].append(statistics.mean(r.get("output_tokens", 0) for r in rs))
            per_seed["cost_usd"].append(statistics.mean(r.get("cost_usd", 0.0) for r in rs))
            per_seed["latency_s"].append(statistics.mean(r.get("latency_s", 0.0) for r in rs))
            per_seed["errors"].append(sum(1 for r in rs if r.get("error")))
            if cfg.startswith("b2"):
                per_seed["steps"].append(statistics.mean(r.get("steps", 0) for r in rs))
                per_seed["model_calls"].append(statistics.mean(r.get("model_calls", 0) for r in rs))
                per_seed["stopped_at_limit"].append(
                    sum(1 for r in rs if r.get("stop_reason") in ("step_limit", "budget")) / len(rs))
                per_seed["read_tokens"].append(statistics.mean(r.get("read_tokens", 0) for r in rs))
                per_seed["answered_early"].append(sum(1 for r in rs if r.get("stop_reason") == "answered_early") / len(rs))
        all_seeds = [all(v) for v in detected_by_case.values()]
        summary[cfg] = {
            "seeds": len(seeds),
            **{k: [v for v in vals if v is not None] for k, vals in per_seed.items()},
            "detected_all_seeds": sum(all_seeds) / len(all_seeds) if all_seeds else None,
            "per_case_detection": {cid: sum(v) / len(v) for cid, v in sorted(detected_by_case.items())},
        }
    return summary


def render(summary: dict, cases: dict[str, dict], rows: list[dict], meta: dict) -> str:
    n_def = sum(1 for c in cases.values() if c["kind"] == "defect")
    n_clean = len(cases) - n_def
    ctx_counts = defaultdict(int)
    for c in cases.values():
        if c["kind"] == "defect":
            ctx_counts[c["context_needed"]] += 1
    lines = [
        f"# Results: {meta.get('model', '?')}",
        "",
        f"{n_def} defect cases ({', '.join(f'{k} {v}' for k, v in sorted(ctx_counts.items()))}), {n_clean} clean cases; "
        f"seeds per config: {', '.join(f'{k} {v['seeds']}' for k, v in summary.items())}. "
        "Percentages are means over seeds, with the min-max across seeds in parentheses.",
        "",
    ]
    cfgs = list(summary)
    header = "| Metric | " + " | ".join(c.upper() for c in cfgs) + " |"
    lines += [header, "|---|" + "---|" * len(cfgs)]

    def row(label, key, pct=True):
        lines.append(f"| {label} | " + " | ".join(_fmt(summary[c].get(key, []), pct) for c in cfgs) + " |")

    row("Detection (all defects)", "detection")
    for ctx in ("local", "same_file", "cross_file"):
        if ctx_counts.get(ctx):
            row(f"  {ctx.replace('_', ' ')} ({ctx_counts[ctx]})", f"detection_{ctx}")
    lines.append("| Detected in every seed | " + " | ".join(
        f"{100 * summary[c]['detected_all_seeds']:.0f}%" if summary[c]["detected_all_seeds"] is not None else "-" for c in cfgs) + " |")
    row("False alarm on clean (any)", "false_alarm")
    row("False alarm on clean (high/medium)", "false_alarm_serious")
    row("Findings per case", "findings_per_case", pct=False)
    row("Unmatched findings per defect case", "unmatched_per_defect_case", pct=False)
    row("Invalid citations (of all findings)", "invalid_citation_rate")
    row("Evidence span in context (B2: read by the agent)", "evidence_in_context")
    if any(c.startswith("b2") for c in cfgs):
        row("Tool calls per review (B2)", "steps", pct=False)
        row("Model calls per review (B2)", "model_calls", pct=False)
        row("Stopped by a step or budget limit (B2)", "stopped_at_limit")
        row("Tool output read per review, tokens (B2)", "read_tokens", pct=False)
    if "b2-explore" in cfgs:
        row("Answered before the required tool calls (B2-explore)", "answered_early")
    row("Input tokens per review", "input_tokens", pct=False)
    row("Output tokens per review", "output_tokens", pct=False)
    lines.append("| Cost per review (USD) | " + " | ".join(
        f"{statistics.mean(summary[c]['cost_usd']):.4f}" if summary[c]["cost_usd"] else "-" for c in cfgs) + " |")
    row("Model latency per review (s)", "latency_s", pct=False)
    lines.append("| Errors (rows) | " + " | ".join(str(sum(summary[c]["errors"])) for c in cfgs) + " |")

    lines += ["", "## Per case (fraction of seeds detected)", "", "| Case | Context | Title | " + " | ".join(c.upper() for c in cfgs) + " |",
              "|---|---|---|" + "---|" * len(cfgs)]
    for cid, case in sorted(cases.items()):
        if case["kind"] != "defect":
            continue
        cells = [f"{summary[c]['per_case_detection'].get(cid, 0):.2f}" for c in cfgs]
        lines.append(f"| {cid} | {case['context_needed']} | {case['title']} | " + " | ".join(cells) + " |")

    lines += ["", "## Clean cases: findings raised (all seeds)", ""]
    for row_ in sorted(rows, key=lambda r: (r["case_id"], r["config"], r["seed"])):
        case = cases.get(row_["case_id"])
        if case and case["kind"] == "clean" and row_.get("findings"):
            for f in row_["findings"]:
                lines.append(f"- {row_['case_id']} {row_['config']} s{row_['seed']}: [{f['severity']}] {f['file']}:{f['line']} {f['title']}")

    lines += ["", "## Matched findings on defect cases (check the explanations by hand)", ""]
    for row_ in sorted(rows, key=lambda r: (r["case_id"], r["config"], r["seed"])):
        case = cases.get(row_["case_id"])
        if case and case["kind"] == "defect":
            for f in row_.get("findings", []):
                if _hits(f, case):
                    lines.append(f"- {row_['case_id']} {row_['config']} s{row_['seed']}: {f['file']}:{f['line']} {f['title']}")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--verified-only", action="store_true", help="drop findings that fail the citation check before grading")
    args = ap.parse_args()
    run_dir = Path(args.run_dir)
    rows = [json.loads(l) for l in (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    # Keep the last row per (case, config, seed) in case of resumed runs.
    latest = {}
    for r in rows:
        latest[(r["case_id"], r["config"], r["seed"])] = r
    rows = list(latest.values())
    meta = json.loads((run_dir / "meta.json").read_text()) if (run_dir / "meta.json").exists() else {}
    cases = {c["id"]: c for c in load_cases() if c["id"] in {r["case_id"] for r in rows}}
    summary = summarize(rows, cases, verified_only=args.verified_only)
    suffix = "-verified" if args.verified_only else ""
    (run_dir / f"metrics{suffix}.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    report = render(summary, cases, rows, meta)
    (run_dir / f"report{suffix}.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
