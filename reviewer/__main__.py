"""Review one merge request from the command line.

    uv run python -m reviewer --case mm-d01 --config b1          # a benchmark case
    uv run python -m reviewer --case mm-d01 --config b0 --show-context
    uv run python -m reviewer --repo path/to/checkout --diff change.diff --config b1 --title "..."

Read-only: it prints findings and never posts comments or edits files. The
trace of the review is written to runs/adhoc/.
"""

from __future__ import annotations

import argparse
import json
import textwrap
from pathlib import Path

from reviewer.llm import LM, LMError
from reviewer.pipeline import CONFIGS, ReviewInput, review

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", choices=CONFIGS, default="b1")
    ap.add_argument("--case", help="benchmark case id, e.g. mm-d01")
    ap.add_argument("--repo", help="checkout with the change applied (with --diff)")
    ap.add_argument("--diff", help="unified diff file (with --repo)")
    ap.add_argument("--title", default="")
    ap.add_argument("--description", default="")
    ap.add_argument("--model", default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--show-context", action="store_true", help="B1: print the retrieved spans; B2: print the reason for each tool call")
    ap.add_argument("--json", action="store_true", help="print the raw result as JSON")
    args = ap.parse_args()

    from bench.cases_io import load_cases, read_diff, read_rules

    case = None
    if args.case:
        from bench.repos import checkout_case

        case = load_cases([args.case])[0]
        repo = checkout_case(case, Path(case["diff_path"]))
        inp = ReviewInput(repo=repo, diff=read_diff(case), title=case["title"],
                          description=case["description"], rules=read_rules())
    elif args.repo and args.diff:
        inp = ReviewInput(repo=Path(args.repo), diff=Path(args.diff).read_text(encoding="utf-8"),
                          title=args.title, description=args.description, rules=read_rules())
    else:
        ap.error("give --case, or --repo and --diff")

    name = args.case or Path(args.diff).stem
    trace = ROOT / "runs" / "adhoc" / f"{name}__{args.config}__s{args.seed}.jsonl"
    try:
        result = review(inp, args.config, LM(args.model), sample=args.seed, trace_path=trace)
    except LMError as exc:
        raise SystemExit(f"model call failed: {exc}")

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return
    print(f"== {name} | {args.config.upper()} | {inp.title}")
    if args.config.startswith("b2"):
        print(f"-- agent: {result.steps} tool calls, {result.model_calls} model calls, stopped: {result.stop_reason}")
        for call in result.tool_calls:
            shown = ", ".join(f"{k}={v!r}" for k, v in (call["args"] or {}).items()) if isinstance(call["args"], dict) else call["args"]
            flags = "".join([" [masked later]" if call.get("masked") else "", " [truncated]" if call.get("truncated") else ""])
            print(f"   {call['step']:>2}. {call['tool']}({shown}) -> {call['summary']}{flags}")
            if args.show_context and call.get("thought"):
                print(textwrap.indent(textwrap.fill(call["thought"], 96), "       "))
    elif result.context_spans:
        files = sorted({s["file"] for s in result.context_spans})
        print(f"-- retrieved {len(result.context_spans)} spans (~{result.context_tokens} tokens) from {len(files)} files: {', '.join(files)}")
        if args.show_context:
            for s in result.context_spans:
                print(f"     {s['file']}:{s['start']}-{s['end']}  [{s['reason']}]")
    if result.error:
        print(f"!! {result.error}")
    if not result.findings:
        print("-- no findings")
    for f, status in zip(result.findings, result.verification):
        mark = "ok" if status == "valid" else status
        print(f"\n[{f.severity.upper()}] {f.file}:{f.line}  {f.title}   (citation: {mark})")
        print(textwrap.indent(textwrap.fill(f.explanation, 100), "    "))
        if f.suggested_fix:
            print(textwrap.indent(textwrap.fill("Fix: " + f.suggested_fix, 100), "    "))
    print(f"\n-- {result.input_tokens} in / {result.output_tokens} out tokens, ${result.cost_usd:.4f}, "
          f"{result.latency_s:.1f}s model time; trace: {trace.relative_to(ROOT)}")
    if case and case["kind"] == "defect":
        from evaluation.grade import _hits

        hit = any(_hits(f.to_dict(), case) for f in result.findings)
        print(f"-- label: {'DETECTED' if hit else 'MISSED'} - {case['defect']['summary']}")
    elif case:
        print(f"-- label: clean change; {'FALSE ALARM' if result.findings else 'correctly no findings'}")


if __name__ == "__main__":
    main()
