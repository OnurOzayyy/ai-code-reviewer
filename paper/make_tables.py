"""Write the final paper's tables and numbers from the committed final run.

    uv run python paper/make_tables.py results/final-2026-12-08     # from the repository root

Reads results.jsonl, metrics.json, meta.json and hand_check.json from the run folder and
writes paper/tables/*.tex and paper/numbers.tex (one macro per number the
text quotes), so no number in the paper is typed by hand. No model calls.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from bench.cases_io import load_cases  # noqa: E402
from evaluation.grade import grade_row  # noqa: E402

run = Path(sys.argv[1])
out_dir = Path(__file__).resolve().parent
rows = [json.loads(line) for line in (run / "results.jsonl").read_text().splitlines() if line.strip()]
metrics = json.loads((run / "metrics.json").read_text())
meta = json.loads((run / "meta.json").read_text())
hand = json.loads((run / "hand_check.json").read_text())
cases = {c["id"]: c for c in load_cases(meta["cases"])}

CFGS = ["b0", "b1", "b2", "b2-nomask", "b2-explore"]
NAMES = {"b0": "B0", "b1": "B1", "b2": "B2", "b2-nomask": "B2-nomask", "b2-explore": "B2-explore", "b3": "B3"}
MACRO = {"b0": "Bzero", "b1": "Bone", "b2": "Btwo", "b2-nomask": "Btwonomask", "b2-explore": "Btwoexplore",
         "b3": "Bthree"}  # TeX names: letters only
SEEDS = sorted({r["seed"] for r in rows})
DEFECTS = sorted(c for c in cases if cases[c]["kind"] == "defect")
CLEANS = sorted(c for c in cases if cases[c]["kind"] == "clean")
CTX = {c: cases[c]["context_needed"] for c in DEFECTS}

# B3 (sandboxed agent, run with Harbor) is stored separately: run/b3/results.jsonl, run/b3/meta.json.
b3_rows = [json.loads(line) for line in (run / "b3" / "results.jsonl").read_text().splitlines() if line.strip()]
b3_meta = json.loads((run / "b3" / "meta.json").read_text())

overrides = {(o["case_id"], o["config"], o["seed"]): o for o in hand["overrides"]}
for (cid, cfg, seed), o in overrides.items():
    r = next(r for r in rows + b3_rows if (r["case_id"], r["config"], r["seed"]) == (cid, cfg, seed))
    assert grade_row(r, cases[cid])["detected"] == o["auto"], f"stale hand check for {cid} {cfg} s{seed}"

# Per review: automatic and hand-checked detection, evidence in context.
rec = {}
for r in rows:
    g = grade_row(r, cases[r["case_id"]])
    key = (r["case_id"], r["config"], r["seed"])
    if cases[r["case_id"]]["kind"] == "defect":
        auto = g["detected"]
        rec[key] = {"auto": auto, "hand": overrides[key]["hand"] if key in overrides else auto,
                    "ev": g["evidence_in_context"], "row": r}
    else:
        rec[key] = {"fa": g["false_alarm"], "row": r}
for r in b3_rows:
    g = grade_row(r, cases[r["case_id"]])
    key = (r["case_id"], "b3", r["seed"])
    proven = bool(r["demonstrating"])
    if cases[r["case_id"]]["kind"] == "defect":
        auto = g["detected"]
        h = overrides[key]["hand"] if key in overrides else auto
        rec[key] = {"auto": auto, "hand": h, "proven": proven, "both": h and proven, "ev": None, "row": r}
    else:
        rec[key] = {"fa": g["false_alarm"], "fa_proven": proven, "row": r}


def rate(cfg, key, ids, seed):
    vals = [rec[(c, cfg, seed)][key] for c in ids]
    return sum(vals) / len(vals)


def pct_range(vals):
    m, lo, hi = 100 * statistics.mean(vals), 100 * min(vals), 100 * max(vals)
    return f"{m:.0f}\\%" if round(lo) == round(hi) else f"{m:.0f}\\% {{\\scriptsize ({lo:.0f}--{hi:.0f})}}"


def per_seed(cfg, key, ids):
    return [rate(cfg, key, ids, s) for s in SEEDS]


def hits(cfg, key="hand", ids=DEFECTS):
    return sum(rec[(c, cfg, s)][key] for c in ids for s in SEEDS)


macros = {}


def macro(name, value):
    macros[name] = value


n_samples = len(DEFECTS) * len(SEEDS)
ctx_ids = {k: [c for c in DEFECTS if CTX[c] == k] for k in ("local", "same_file", "cross_file")}

# ---- Table: main results ------------------------------------------------------------
lines = []


def row(label, cells):
    lines.append(f"{label} & " + " & ".join(cells) + " \\\\")


row(f"Detection, hand-checked ({len(DEFECTS)} defects)", [pct_range(per_seed(c, "hand", DEFECTS)) for c in CFGS])
for k, label in (("local", "local"), ("same_file", "same file"), ("cross_file", "cross file")):
    row(f"\\quad {label} ({len(ctx_ids[k])})", [pct_range(per_seed(c, "hand", ctx_ids[k])) for c in CFGS])
row("Detection, automatic (location only)", [pct_range(per_seed(c, "auto", DEFECTS)) for c in CFGS])
row(f"Detected in all {len(SEEDS)} samples, hand-checked",
    [f"{100 * sum(all(rec[(d, c, s)]['hand'] for s in SEEDS) for d in DEFECTS) / len(DEFECTS):.0f}\\%" for c in CFGS])
row(f"False alarm on clean ({len(CLEANS)}), any finding", [pct_range(per_seed(c, "fa", CLEANS)) for c in CFGS])
row("False alarm on clean, high or medium", [pct_range(metrics[c]["false_alarm_serious"]) for c in CFGS])
row("Invalid citations (of all findings)", [pct_range(metrics[c]["invalid_citation_rate"]) for c in CFGS])
row("Evidence span in context", ["--"] + [pct_range(metrics[c]["evidence_in_context"]) for c in CFGS[1:]])
row("Tool calls per review", ["--", "--"] + [f"{statistics.mean(metrics[c]['steps']):.2f}" for c in CFGS[2:]])
row("Input tokens per review", [f"{statistics.mean(metrics[c]['input_tokens']):,.0f}" for c in CFGS])
row("Output tokens per review", [f"{statistics.mean(metrics[c]['output_tokens']):,.0f}" for c in CFGS])
row("Cost per review (USD)", [f"{statistics.mean(metrics[c]['cost_usd']):.4f}" for c in CFGS])
row("Model latency per review (s)", [f"{statistics.mean(metrics[c]['latency_s']):.1f}" for c in CFGS])
(out_dir / "tables" / "main.tex").write_text("\n".join(lines) + "\n")

# ---- Table: per case (hand-checked hits out of the seeds) -----------------------------
CTX_SHORT = {"local": "local", "same_file": "same", "cross_file": "cross"}
lines = []
for d in DEFECTS:
    cells = []
    for c in CFGS + ["b3"]:
        h = sum(rec[(d, c, s)]["hand"] for s in SEEDS)
        a = sum(rec[(d, c, s)]["auto"] for s in SEEDS)
        cells.append(f"{h}" + (f"{{\\scriptsize ({a})}}" if a != h else ""))
    lines.append(f"{d.replace('mm-', '')} & {CTX_SHORT[CTX[d]]} & " + " & ".join(cells) + " \\\\")
SHORT = {
    "mm-d01": "\\texttt{is\\_collection} now accepts dicts; \\texttt{List} and \\texttt{Nested(many=True)} rely on it to reject them",
    "mm-d02": "schemas no longer registered by module path, which \\texttt{get\\_class} tells users to use",
    "mm-d03": "failed fields return \\texttt{None} instead of \\texttt{missing}, so invalid fields leak into loaded data",
    "mm-d04": "refactor swaps inclusive and exclusive comparisons for \\texttt{Range}'s upper bound",
    "mm-d05": "removed boolean check: \\texttt{float(True)} makes booleans valid timestamps",
    "mm-d06": "\\texttt{Field.serialize} passes \\texttt{missing} on; fields expect \\texttt{None}, so dumps emit or crash",
    "mm-d07": "error nesting for collections flips from \\{index: \\{field\\}\\} to \\{field: \\{index\\}\\}",
    "mm-d08": "narrowed \\texttt{except} breaks the documented fallback to \\texttt{getattr} (e.g.\\ namedtuples)",
}
assert set(SHORT) == set(DEFECTS), "describe every defect case"
described = []
for d, line in zip(DEFECTS, lines):
    name, ctx, rest = line.split(" & ", 2)
    described.append(f"{name} & {ctx} & {SHORT[d]} & {rest}")
(out_dir / "tables" / "cases_described.tex").write_text("\n".join(described) + "\n")

# ---- Table: RQ3, non-local defect samples ----------------------------------------------
nonlocal_ids = [d for d in DEFECTS if CTX[d] != "local"]
lines = []
for c in CFGS[1:]:
    cnt = Counter()
    for d in nonlocal_ids:
        for s in SEEDS:
            x = rec[(d, c, s)]
            cnt[("hit" if x["hand"] else "miss") + ("_ev" if x["ev"] else "_noev")] += 1
    total_miss = cnt["miss_ev"] + cnt["miss_noev"]
    lines.append(f"{NAMES[c]} & {cnt['hit_ev']} & {cnt['hit_noev']} & {cnt['miss_ev']} & {cnt['miss_noev']} & "
                 f"{cnt['miss_ev']}/{total_miss} \\\\")
    key = MACRO[c]
    macro(f"missEv{key}", str(cnt["miss_ev"]))
    macro(f"missAll{key}", str(total_miss))
(out_dir / "tables" / "rq3.tex").write_text("\n".join(lines) + "\n")
macro("nNonlocalSamples", str(len(nonlocal_ids) * len(SEEDS)))

# ---- Figure: detection (hand-checked) and evidence in context, mean with min-max over seeds
def bar(cfg, values):
    m, lo, hi = 100 * statistics.mean(values), 100 * min(values), 100 * max(values)
    return f"({NAMES[cfg]},{m:.1f}) += (0,{hi - m:.1f}) -= (0,{m - lo:.1f})"


fig = [
    "\\addplot+[error bars/.cd, y dir=both, y explicit] coordinates {"
    + " ".join(bar(c, per_seed(c, "hand", DEFECTS)) for c in CFGS + ["b3"]) + "};",
    "\\addplot+[error bars/.cd, y dir=both, y explicit] coordinates {"
    + " ".join(bar(c, metrics[c]["evidence_in_context"]) for c in CFGS[1:]) + "};",
]
(out_dir / "tables" / "fig_detection.tex").write_text("\n".join(fig) + "\n")

# ---- Numbers quoted in the text -------------------------------------------------------
for c in CFGS:
    key = MACRO[c]
    macro(f"det{key}", f"{100 * hits(c) / n_samples:.0f}\\%")
    macro(f"hits{key}", str(hits(c)))
    macro(f"autoDet{key}", f"{100 * hits(c, 'auto') / n_samples:.0f}\\%")
    macro(f"fa{key}", f"{100 * statistics.mean(per_seed(c, 'fa', CLEANS)):.0f}\\%")
    macro(f"cost{key}", f"\\${statistics.mean(metrics[c]['cost_usd']):.4f}")
    macro(f"lat{key}", f"{statistics.mean(metrics[c]['latency_s']):.1f}")
    if c != "b0":
        macro(f"ev{key}", f"{100 * statistics.mean(metrics[c]['evidence_in_context']):.0f}\\%")
    if c.startswith("b2"):
        rs = [rec[(d, c, s)]["row"] for d in DEFECTS + CLEANS for s in SEEDS]
        macro(f"steps{key}", f"{statistics.mean(metrics[c]['steps']):.2f}")
        macro(f"zero{key}", str(sum(1 for r in rs if not r["steps"])))
        macro(f"zeroClean{key}", str(sum(1 for d in CLEANS for s in SEEDS if not rec[(d, c, s)]["row"]["steps"])))
        macro(f"reads{key}", f"{statistics.mean(metrics[c]['read_tokens']):,.0f}")
        macro(f"maxRead{key}", f"{max(r['read_tokens'] for r in rs):,}")
        macro(f"masked{key}", str(sum(1 for r in rs for t in r["tool_calls"] if t.get("masked"))))
        macro(f"limit{key}", str(sum(1 for r in rs if r["stop_reason"] in ("step_limit", "budget"))))
        tools = Counter(t["tool"] for r in rs for t in r["tool_calls"])
        macro(f"readCalls{key}", str(tools["read_file"]))
        macro(f"searchCalls{key}", str(tools["search_code"]))
        macro(f"listCalls{key}", str(tools["list_dir"]))
        macro(f"toolErrors{key}", str(sum(1 for r in rs for t in r["tool_calls"] if t.get("error"))))
        macro(f"nudges{key}", str(sum(r["model_calls"] - r["steps"] - 1 - r["parse_failures"] for r in rs)))
        macro(f"maxSteps{key}", str(max(r["steps"] for r in rs)))
macro("nReviews", str(len(rows)))
macro("nSamples", str(n_samples))
macro("nSeeds", str(len(SEEDS)))
macro("nReviewsPerCfg", str((len(DEFECTS) + len(CLEANS)) * len(SEEDS)))
macro("totalCost", f"\\${sum(r['cost_usd'] for r in rows):.2f}")
macro("nOverrides", str(len(overrides)))
WORDS = {n: w for n, w in enumerate("Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve".split())}
macro("nWrongTriggerWord", WORDS[sum(1 for o in overrides.values() if o["auto"] and not o["hand"])])
macro("nHandChecked", str(sum(len(r["findings"]) for (cid, *_), x in rec.items() if cid in DEFECTS for r in [x["row"]])))

# ---- B3: the sandboxed agent, next to the two agents it is closest to ---------------------
b3_n = len(b3_rows)
b3_cost = (b3_meta["spend_after_usd"] - b3_meta["spend_before_usd"]) / b3_n
b3_mean = lambda key: statistics.mean(r[key] for r in b3_rows if r[key] is not None)
lines = []
row(f"Detection, hand-checked ({len(DEFECTS)} defects)", [pct_range(per_seed(c, "hand", DEFECTS)) for c in ("b2", "b2-explore", "b3")])
row("Proven by a test (passes before, fails after)", ["--", "--", pct_range(per_seed("b3", "proven", DEFECTS))])
row("Detected and proven", ["--", "--", pct_range(per_seed("b3", "both", DEFECTS))])
row(f"Detected in all {len(SEEDS)} samples, hand-checked",
    [f"{100 * sum(all(rec[(d, c, s)]['hand'] for s in SEEDS) for d in DEFECTS) / len(DEFECTS):.0f}\\%" for c in ("b2", "b2-explore", "b3")])
row(f"False alarm on clean ({len(CLEANS)}), any finding", [pct_range(per_seed(c, "fa", CLEANS)) for c in ("b2", "b2-explore", "b3")])
row("Clean reviews with a passing-then-failing test", ["--", "--", f"{sum(rec[(d, 'b3', s)]['fa_proven'] for d in CLEANS for s in SEEDS)} of {len(CLEANS) * len(SEEDS)}"])
row("Tool or shell calls per review", [f"{statistics.mean(metrics[c]['steps']):.1f}" for c in ("b2", "b2-explore")] + [f"{b3_mean('steps'):.1f}"])
row("Input tokens per review", [f"{statistics.mean(metrics[c]['input_tokens']):,.0f}" for c in ("b2", "b2-explore")] + [f"{b3_mean('input_tokens'):,.0f}"])
row("Cost per review (USD)", [f"{statistics.mean(metrics[c]['cost_usd']):.4f}" for c in ("b2", "b2-explore")] + [f"{b3_cost:.4f}"])
row("Time per review (s)", [f"{statistics.mean(metrics[c]['latency_s']):.1f}" for c in ("b2", "b2-explore")] + [f"{b3_mean('latency_s'):.0f}"])
(out_dir / "tables" / "b3.tex").write_text("\n".join(lines) + "\n")

key = MACRO["b3"]
n_b3_samples = len(DEFECTS) * len(SEEDS)
macro(f"det{key}", f"{100 * hits('b3') / n_b3_samples:.0f}\\%")
macro(f"hits{key}", str(hits("b3")))
macro(f"autoDet{key}", f"{100 * hits('b3', 'auto') / n_b3_samples:.0f}\\%")
macro(f"proven{key}", f"{100 * hits('b3', 'proven') / n_b3_samples:.0f}\\%")
macro(f"provenHits{key}", str(hits("b3", "proven")))
macro(f"both{key}", f"{100 * hits('b3', 'both') / n_b3_samples:.0f}\\%")
macro(f"fa{key}", f"{100 * statistics.mean(per_seed('b3', 'fa', CLEANS)):.0f}\\%")
macro(f"faProven{key}", str(sum(rec[(d, "b3", s)]["fa_proven"] for d in CLEANS for s in SEEDS)))
macro(f"steps{key}", f"{b3_mean('steps'):.1f}")
macro(f"inTok{key}", f"{b3_mean('input_tokens'):,.0f}")
macro(f"cost{key}", f"\\${b3_cost:.4f}")
macro(f"lat{key}", f"{b3_mean('latency_s'):.0f}")
macro(f"n{key}", str(b3_n))
macro(f"totalCost{key}", f"\\${b3_meta['spend_after_usd'] - b3_meta['spend_before_usd']:.2f}")
macro(f"netCmds{key}", str(sum(1 for r in b3_rows if r["network_commands"])))
macro(f"noTests{key}", str(sum(1 for r in b3_rows if cases[r["case_id"]]["kind"] == "defect" and not r["n_tests"])))
macro(f"allSeeds{key}", str(sum(all(rec[(d, "b3", s)]["hand"] for s in SEEDS) for d in DEFECTS)))

# ---- LocAgent: does a code graph reach the evidence? (evaluation/locagent_reach.py) --------
reach = json.loads((run / "locagent_reach.json").read_text())
with_ev = {d: c for d, c in reach["cases"].items() if c["evidence_spans"] and CTX[d] != "local"}
macro("graphReach", str(sum(all(c["graph_evidence_reached"]) for c in with_ev.values())))
macro("graphReachAny", str(sum(any(c["graph_evidence_reached"]) for c in with_ev.values())))
macro("boneReach", str(sum(c["configs"].get("b1", "0/1").split("/")[0] == c["configs"].get("b1", "0/1").split("/")[1] for c in with_ev.values())))
macro("nNonlocal", str(len(with_ev)))
macro("graphSeeds", str(reach["seeds"]))
macro("graphHops", str(reach["hops"]))
macro("graphLinesMin", str(min(c["graph_lines"][0] for c in with_ev.values())))
macro("graphLinesMax", str(max(c["graph_lines"][1] for c in with_ev.values())))

# ---- Test code in context, and the rerun with tests/ hidden (evaluation.test_exposure, run --hide-tests) ----
exposure = json.loads((run / "test_exposure.json").read_text())
macro("testSeen", str(len(exposure["exposed"])))
macro("testSeenOf", str(exposure["read_only_defect_reviews"]))
nt_rows = {(r["case_id"], r["config"], r["seed"]): r for r in
           (json.loads(line) for line in (run / "notests" / "results.jsonl").read_text().splitlines() if line.strip())}
nt_hand = json.loads((run / "notests" / "hand_check.json").read_text())
nt_over = {(o["case_id"], o["config"], o["seed"]): o for o in nt_hand["overrides"]}
nt_checked = {(o["case_id"], o["config"], o["seed"]): o["hand"] for o in nt_hand["checked_changed_rows"]}
same_reply = lambda a, b: [(f["file"], f["line"], f.get("explanation")) for f in a["findings"]] == \
    [(f["file"], f["line"], f.get("explanation")) for f in b["findings"]]
shifts = []
for c in CFGS[1:]:
    hidden_hits = 0
    for d in DEFECTS:
        for s in SEEDS:
            key, r = (d, c, s), nt_rows[(d, c, s)]
            auto = grade_row(r, cases[d])["detected"]
            if same_reply(r, rec[key]["row"]):
                h = rec[key]["hand"]  # same reply as the final run: same verdict
            elif key in nt_over:
                assert nt_over[key]["auto"] == auto, f"stale hidden-tests override for {key}"
                h = nt_over[key]["hand"]
            elif auto:
                assert key in nt_checked, f"hidden-tests hit not hand-checked: {key}"
                h = nt_checked[key]
            else:
                h = False
            hidden_hits += h
    shifts.append(abs(hidden_hits - hits(c)))
    macro(f"hidDet{MACRO[c]}", f"{100 * hidden_hits / n_samples:.0f}\\%")
    hidden_fa = [bool(nt_rows[(k, c, s)]["findings"]) for k in CLEANS for s in SEEDS]
    assert sum(hidden_fa) == sum(rec[(k, c, s)]["fa"] for k in CLEANS for s in SEEDS), f"false alarms changed for {c}"
macro("hidMaxShift", str(max(shifts)))

lines = [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in sorted(macros.items())]
(out_dir / "numbers.tex").write_text("% Generated by make_tables.py; do not edit.\n" + "\n".join(lines) + "\n")
print(f"wrote tables/main.tex, tables/cases_described.tex, tables/rq3.tex, tables/b3.tex, tables/fig_detection.tex and numbers.tex ({len(macros)} macros)")
