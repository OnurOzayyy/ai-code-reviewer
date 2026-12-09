"""Collect a Harbor job of B3 trials into the results format, and audit the agents' commands.

    uv run python -m sandbox.summarize workdir/sandbox-jobs/b3-final results/final-2026-12-08

Writes, under <run>/b3/:
- results.jsonl: one row per trial (case_id, config "b3", seed, findings in the
  B0-B2 format, the tests that demonstrate a change, tokens, steps, latency);
- trials/<case>__s<seed>/: the agent's findings.json and test_review.py, the
  verifier's per-test outcomes, and every shell command the agent ran;
- audit.json: commands that could have fetched code from the network
  (pip, git clone, curl, ...). The instruction forbids downloading marshmallow
  or its tests, and the run could not enforce that with a network allowlist.

Seeds are the attempt order of each case within the job (by start time).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

NETWORK = re.compile(r"\b(pip3?|uv|easy_install)\s+(install|download|add|pip)\b|\bgit\s+(clone|fetch|pull)\b"
                     r"|\bcurl\b|\bwget\b|pypi|github\.com|https?://|\burllib\b|\brequests\.get\b|\bsocket\b")


def _commands(traj: dict) -> list[str]:
    out = []
    for msg in traj.get("messages", []):
        for call in msg.get("tool_calls") or []:
            try:
                out.append(json.loads(call["function"]["arguments"]).get("command", ""))
            except (KeyError, ValueError, AttributeError):
                out.append(str(call))
    return out


def _parse_findings(path: Path) -> tuple[list[dict], str | None]:
    if not path.exists():
        return [], "no findings.json"
    try:
        data = json.loads(path.read_text())
        findings = data["findings"] if isinstance(data, dict) else data
        return [f for f in findings if isinstance(f, dict) and "file" in f and "line" in f], None
    except (ValueError, KeyError, TypeError) as exc:
        return [], f"unparseable findings.json: {exc}"


def main() -> None:
    job, run = Path(sys.argv[1]), Path(sys.argv[2])
    out = run / "b3"
    if out.exists():
        shutil.rmtree(out)
    (out / "trials").mkdir(parents=True)

    trials = []
    for result_path in sorted(job.glob("*/result.json")):
        r = json.loads(result_path.read_text())
        trials.append((r["task_name"].split("/")[-1], r["started_at"], result_path.parent, r))
    trials.sort(key=lambda t: (t[0], t[1]))

    rows, audit, seen = [], [], {}
    for case_id, started, tdir, r in trials:
        seed = seen.get(case_id, 0)
        seen[case_id] = seed + 1
        vdir, adir = tdir / "verifier", tdir / "agent"
        details = json.loads((vdir / "details.json").read_text()) if (vdir / "details.json").exists() else {}
        findings, findings_error = _parse_findings(vdir / "findings.json")
        traj_path = adir / "mini-swe-agent.trajectory.json"
        traj = json.loads(traj_path.read_text()) if traj_path.exists() else {}
        commands = _commands(traj)
        flagged = [c for c in commands if NETWORK.search(c)]
        agent = r.get("agent_result") or {}
        t0 = datetime.fromisoformat(r["agent_execution"]["started_at"]) if r.get("agent_execution") else None
        t1 = datetime.fromisoformat(r["agent_execution"]["finished_at"]) if r.get("agent_execution") else None
        row = {
            "case_id": case_id, "config": "b3", "seed": seed, "trial": tdir.name,
            "findings": findings, "findings_error": findings_error,
            "verification": [], "context_spans": [],
            "reward": (r.get("verifier_result") or {}).get("rewards", {}).get("reward"),
            "demonstrating": details.get("demonstrating", []),
            "n_tests": len(details.get("base", {})),
            "base_failures": [t for t, o in details.get("base", {}).items() if o != "passed"],
            "forbidden": details.get("forbidden", []),
            "steps": len(commands), "exit_status": (traj.get("info") or {}).get("exit_status"),
            "input_tokens": agent.get("n_input_tokens"), "cached_tokens": agent.get("n_cache_tokens"),
            "output_tokens": agent.get("n_output_tokens"),
            "latency_s": round((t1 - t0).total_seconds(), 1) if t0 and t1 else None,
            "exception": (r.get("exception_info") or {}).get("exception_type"),
            "network_commands": flagged,
        }
        rows.append(row)
        if flagged:
            audit.append({"case_id": case_id, "seed": seed, "commands": flagged})

        keep = out / "trials" / f"{case_id}__s{seed}"
        keep.mkdir()
        for name in ("findings.json", "test_review.py", "details.json", "pytest-base.txt", "pytest-mr.txt"):
            if (vdir / name).exists():
                shutil.copy(vdir / name, keep / name)
        (keep / "commands.txt").write_text("\n\n".join(f"$ {c}" for c in commands) + "\n")

    with (out / "results.jsonl").open("w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    (out / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    print(f"{len(rows)} trials -> {out}; {len(audit)} with network-like commands")
    for row in rows:
        print(f"{row['case_id']} s{row['seed']} reward={row['reward']} findings={len(row['findings'])} "
              f"demonstrating={len(row['demonstrating'])} tests={row['n_tests']} steps={row['steps']} "
              f"exc={row['exception']} net={len(row['network_commands'])}")


if __name__ == "__main__":
    main()
