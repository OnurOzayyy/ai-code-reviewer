"""Deterministic tests: no network, no model. Run with `uv run python -m unittest` or `uv run pytest`."""

from __future__ import annotations

import json
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from bench.cases_io import load_cases
from evaluation.grade import grade_row, summarize
from reviewer import prompts
from reviewer.agent import AgentConfig, RepoTools, ToolError
from reviewer.diffs import parse_diff
from reviewer.findings import Finding, ParseError, parse_findings
from reviewer.llm import ScriptedLM
from reviewer.pipeline import ReviewInput, review
from reviewer.retrieval import retrieve_context
from reviewer.verify import verify_finding

LIB = textwrap.dedent(
    """\
    def helper(x):
        return x + 1


    def other():
        return 0
    """
)
LIB_NEW = LIB.replace("return x + 1", "return x - 1")
APP = textwrap.dedent(
    """\
    from lib import helper


    def use_it(n):
        total = helper(n)
        return total * 2
    """
)


def make_repo(tmp: Path) -> tuple[Path, str]:
    """A two-file git repo where lib.helper changes and app.use_it calls it."""
    repo = tmp / "repo"
    repo.mkdir()
    (repo / "lib.py").write_text(LIB)
    (repo / "app.py").write_text(APP)
    for cmd in (["git", "init", "-q"], ["git", "add", "."],
                ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=repo, check=True)
    (repo / "lib.py").write_text(LIB_NEW)
    diff = subprocess.run(["git", "diff"], cwd=repo, check=True, capture_output=True, text=True).stdout
    return repo, diff


class DiffTests(unittest.TestCase):
    def test_parse_lines_and_hunks(self):
        with tempfile.TemporaryDirectory() as d:
            _, diff = make_repo(Path(d))
        files = parse_diff(diff)
        self.assertEqual([f.path for f in files], ["lib.py"])
        self.assertEqual(files[0].added_lines, [2])
        self.assertEqual(files[0].removed_lines, [2])
        self.assertEqual(files[0].hunk_ranges, [(2, 2)])

    def test_pure_deletion_maps_to_next_line(self):
        diff = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,2 @@\n a = 1\n-b = 2\n c = 3\n"
        self.assertEqual(parse_diff(diff)[0].hunk_ranges, [(2, 2)])


class FindingTests(unittest.TestCase):
    def test_parse_fenced_json(self):
        text = '```json\n{"findings": [{"file": "./a.py", "line": "3", "severity": "Critical", "title": "t"}]}\n```'
        (f,) = parse_findings(text)
        self.assertEqual((f.file, f.line, f.severity), ("a.py", 3, "high"))

    def test_empty_and_errors(self):
        self.assertEqual(parse_findings('{"findings": []}'), [])
        with self.assertRaises(ParseError):
            parse_findings('{"findings": [{"file": "a.py"}]}')
        with self.assertRaises(ParseError):
            parse_findings("no json here")


class VerifyTests(unittest.TestCase):
    def test_statuses(self):
        with tempfile.TemporaryDirectory() as d:
            repo, diff = make_repo(Path(d))
            ok = Finding("lib.py", 2, "high", "t", evidence="    return x - 1")
            far = Finding("lib.py", 2, "high", "t", evidence="from lib import helper")
            moved = Finding("lib.py", 6, "high", "t", evidence="def helper(x):")
            fake = Finding("lib.py", 2, "high", "t", evidence="return x * 42")
            removed = Finding("lib.py", 2, "high", "t", evidence="-    return x + 1")
            self.assertEqual(verify_finding(repo, ok, diff), "valid")
            self.assertEqual(verify_finding(repo, far, diff), "quote_not_found")
            self.assertEqual(verify_finding(repo, fake, diff), "quote_not_found")
            self.assertEqual(verify_finding(repo, removed, diff), "valid")
            self.assertEqual(verify_finding(repo, Finding("nope.py", 1, "low", "t"), diff), "file_not_found")
            self.assertEqual(verify_finding(repo, Finding("lib.py", 99, "low", "t"), diff), "line_out_of_range")
            self.assertIn(verify_finding(repo, moved, diff), ("valid", "quote_elsewhere"))


class RetrievalTests(unittest.TestCase):
    def test_changed_file_and_caller(self):
        with tempfile.TemporaryDirectory() as d:
            repo, diff = make_repo(Path(d))
            context, spans = retrieve_context(repo, diff)
        reasons = {(s.file, s.reason) for s in spans}
        self.assertIn(("lib.py", "changed_file"), reasons)
        self.assertIn(("app.py", "usage:helper"), reasons)
        self.assertIn("total = helper(n)", context)
        caller = next(s for s in spans if s.file == "app.py")
        self.assertEqual((caller.start, caller.end), (4, 6))  # the enclosing function


class PipelineTests(unittest.TestCase):
    REPLY = json.dumps({"findings": [{"file": "lib.py", "line": 2, "severity": "high", "title": "off by two",
                                      "evidence": "return x - 1"}]})

    def test_b0_has_no_context_and_b1_does(self):
        with tempfile.TemporaryDirectory() as d:
            repo, diff = make_repo(Path(d))
            inp = ReviewInput(repo=repo, diff=diff, title="t", rules="r")
            lm0, lm1 = ScriptedLM([self.REPLY]), ScriptedLM([self.REPLY])
            r0 = review(inp, "b0", lm0)
            r1 = review(inp, "b1", lm1, trace_path=Path(d) / "trace.jsonl")
            events = [json.loads(l)["event"] for l in (Path(d) / "trace.jsonl").read_text().splitlines()]
        self.assertNotIn("<repository_context>", lm0.calls[0][1]["content"])
        self.assertIn("<repository_context>", lm1.calls[0][1]["content"])
        self.assertEqual(r0.verification, ["valid"])
        self.assertEqual(len(r1.findings), 1)
        self.assertEqual(events, ["retrieval", "llm_call", "findings"])

    def test_repair_after_bad_reply(self):
        with tempfile.TemporaryDirectory() as d:
            repo, diff = make_repo(Path(d))
            lm = ScriptedLM(["not json", self.REPLY])
            res = review(ReviewInput(repo=repo, diff=diff), "b0", lm)
        self.assertEqual((res.model_calls, res.parse_failures, len(res.findings)), (2, 1, 1))
        self.assertIsNone(res.error)


def tool(name, **args):
    return json.dumps({"thought": "check", "tool": name, "args": args})


class AgentToolTests(unittest.TestCase):
    def test_tools_read_and_search(self):
        with tempfile.TemporaryDirectory() as d:
            repo, _ = make_repo(Path(d))
            tools = RepoTools(repo, AgentConfig(max_read_lines=2))
            text, meta = tools.search_code("helper")
            self.assertIn("app.py:5:", text)
            self.assertEqual(meta["hits"], 3)  # the import, the call and the definition
            text, meta = tools.read_file("app.py", 4, 99)
            self.assertEqual((meta["start"], meta["end"]), (4, 5))  # capped at 2 lines per call
            self.assertIn("    5     total = helper(n)", text)
            self.assertIn("lib.py", tools.list_dir(".")[0])

    def test_tools_stay_inside_the_repo(self):
        with tempfile.TemporaryDirectory() as d:
            repo, _ = make_repo(Path(d))
            (Path(d) / "secret.txt").write_text("key")
            tools = RepoTools(repo, AgentConfig())
            for bad in [("read_file", {"path": "../secret.txt"}), ("read_file", {"path": "/etc/passwd"}),
                        ("read_file", {"path": ".git/config"}), ("list_dir", {"path": ".."}),
                        ("search_code", {"pattern": "key", "path": ".."}), ("run_tests", {}),
                        ("read_file", {"path": "app.py", "mode": "w"}), ("read_file", {})]:
                with self.assertRaises(ToolError, msg=bad):
                    tools.call(*bad)


class AgentTests(unittest.TestCase):
    FINAL = json.dumps({"findings": [{"file": "app.py", "line": 5, "severity": "high",
                                      "title": "caller now gets n - 1", "evidence": "total = helper(n)"}]})

    def run_b2(self, replies, config="b2", **cfg):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        repo, diff = make_repo(Path(d.name))
        (repo / "big.py").write_text("".join(f"VALUE_{i} = {i}  # filler line for the budget tests\n" for i in range(60)))
        lm = ScriptedLM(replies)
        trace = Path(d.name) / "trace.jsonl"
        res = review(ReviewInput(repo=repo, diff=diff, title="t", rules="r"), config, lm,
                     agent=AgentConfig(**cfg) if cfg else None, trace_path=trace)
        events = [json.loads(l) for l in trace.read_text().splitlines()]
        return res, lm, events

    def test_loop_reads_then_answers(self):
        res, lm, events = self.run_b2([tool("search_code", pattern="helper"), tool("read_file", path="app.py"), self.FINAL])
        self.assertEqual((res.steps, res.model_calls, res.stop_reason), (2, 3, "answered"))
        self.assertEqual(res.verification, ["valid"])
        self.assertEqual(res.context_spans, [{"file": "app.py", "start": 1, "end": 6, "reason": "read_file:step2"}])
        first, last = lm.calls[0], lm.calls[-1]
        self.assertIn("search_code", first[0]["content"])  # tool instructions in the system prompt
        self.assertNotIn("<repository_context>", first[1]["content"])
        self.assertIn('<tool_result step="2" tool="read_file">', last[-1]["content"])
        self.assertIn("total = helper(n)", last[-1]["content"])
        self.assertEqual([e["event"] for e in events if e["event"] in ("tool_call", "findings")],
                         ["tool_call", "tool_call", "findings"])

    def test_b0_and_b1_prompts_are_unchanged(self):
        # B2 must not change the B0/B1 prompts, or their cached midpoint replies would no longer match.
        p = prompts.user_prompt(title="t", description="d", diff="x", rules="r", context=None)
        self.assertTrue(p.endswith("\n\nReview the change and reply with the JSON object."))
        self.assertNotIn("search_code", prompts.SYSTEM)

    def test_step_limit_forces_an_answer(self):
        res, lm, _ = self.run_b2([tool("list_dir"), tool("read_file", path="lib.py"), self.FINAL], max_steps=1)
        self.assertEqual((res.steps, res.stop_reason, res.parse_failures), (1, "step_limit", 1))
        self.assertIn("cannot call more tools", lm.calls[1][-1]["content"])
        self.assertEqual(len(res.findings), 1)

    def test_bad_tool_call_is_an_observation(self):
        res, lm, _ = self.run_b2([tool("read_file", path="../../etc/passwd"), self.FINAL])
        self.assertEqual(res.tool_calls[0]["error"], "that path is outside the repository")
        self.assertIn("error: that path is outside", lm.calls[1][-1]["content"])
        self.assertEqual(res.context_spans, [])

    def test_explore_requires_tool_calls(self):
        bad = tool("read_file", path="../../etc/passwd")  # a failed call does not count
        replies = [self.FINAL, bad, tool("search_code", pattern="helper"), tool("read_file", path="app.py"),
                   tool("read_file", path="lib.py"), self.FINAL]
        res, lm, events = self.run_b2(replies, config="b2-explore")
        self.assertEqual((res.steps, res.model_calls, res.stop_reason, res.parse_failures), (4, 6, "answered", 0))
        self.assertIn("at least 3 successful tool calls", lm.calls[0][0]["content"])
        self.assertIn("You have made 0 of the 3", lm.calls[1][-1]["content"])
        self.assertIn("Make at least 3 more", lm.calls[2][-1]["content"])
        self.assertNotIn("more successful tool call", lm.calls[5][-1]["content"])
        self.assertEqual([e["event"] for e in events].count("early_answer"), 1)
        self.assertEqual(len(res.findings), 1)

    def test_explore_accepts_after_repeated_early_answers(self):
        res, lm, _ = self.run_b2([self.FINAL] * 3, config="b2-explore")
        self.assertEqual((res.steps, res.model_calls, res.stop_reason), (0, 3, "answered_early"))
        self.assertEqual(len(res.findings), 1)
        # Plain b2 accepts the first answer and its prompt has no minimum.
        res, lm, _ = self.run_b2([self.FINAL])
        self.assertEqual((res.model_calls, res.stop_reason), (1, "answered"))
        self.assertNotIn("successful tool calls", lm.calls[0][0]["content"])

    def test_masking_keeps_the_budget(self):
        big, app = tool("read_file", path="big.py"), tool("read_file", path="app.py")  # ~830 and ~36 tokens
        res, lm, events = self.run_b2([big, app, self.FINAL], budget_tokens=850, min_room_tokens=50)
        self.assertEqual([c["masked"] for c in res.tool_calls], [True, False])
        self.assertIn("[masked to stay within the context budget: read_file big.py lines 1-60.", lm.calls[2][-3]["content"])
        self.assertIn("mask", [e["event"] for e in events])
        self.assertEqual(res.stop_reason, "answered")
        self.assertLessEqual(res.context_tokens, 850)
        # Without masking the big read does not fit after app.py: it is truncated and the agent must answer.
        res, lm, _ = self.run_b2([app, big, self.FINAL], config="b2-nomask", budget_tokens=850, min_room_tokens=50)
        self.assertEqual([c["masked"] for c in res.tool_calls], [False, False])
        self.assertTrue(res.tool_calls[1]["truncated"])
        self.assertLessEqual(res.context_tokens, 850)
        self.assertEqual(res.stop_reason, "budget")
        self.assertIn("cannot call more tools", lm.calls[2][-1]["content"])

    def test_gives_up_after_repeated_bad_replies(self):
        res, _, _ = self.run_b2(["nope", "still nope", "{}"], max_repairs=2)
        self.assertEqual(res.stop_reason, "error")
        self.assertIn("unusable reply", res.error)


class GradeTests(unittest.TestCase):
    CASE = {"id": "x", "kind": "defect", "context_needed": "cross_file",
            "defect": {"locations": [{"file": "lib.py", "line": 2, "start": 1, "end": 3}]},
            "evidence": [{"file": "app.py", "line": 5, "start": 4, "end": 6}]}
    CLEAN = {"id": "y", "kind": "clean", "context_needed": "local"}

    def row(self, findings, case_id="x", config="b1", seed=0, spans=None):
        return {"case_id": case_id, "config": config, "seed": seed, "findings": findings,
                "verification": ["valid"] * len(findings), "context_spans": spans or []}

    def test_detection_by_change_site_or_caller(self):
        f = lambda file, line: {"file": file, "line": line, "severity": "high", "title": "t"}
        self.assertTrue(grade_row(self.row([f("lib.py", 5)]), self.CASE)["detected"])  # within tolerance
        self.assertTrue(grade_row(self.row([f("app.py", 5)]), self.CASE)["detected"])
        self.assertFalse(grade_row(self.row([f("lib.py", 40)]), self.CASE)["detected"])
        g = grade_row(self.row([], spans=[{"file": "app.py", "start": 4, "end": 6}]), self.CASE)
        self.assertTrue(g["evidence_in_context"])

    def test_summary(self):
        f = {"file": "lib.py", "line": 2, "severity": "low", "title": "t"}
        rows = [self.row([f]), self.row([], seed=1), self.row([f], case_id="y"), self.row([], case_id="y", seed=1)]
        s = summarize(rows, {"x": self.CASE, "y": self.CLEAN})["b1"]
        self.assertEqual(s["detection"], [1.0, 0.0])
        self.assertEqual(s["false_alarm"], [1.0, 0.0])
        self.assertEqual(s["false_alarm_serious"], [0.0, 0.0])
        self.assertEqual(s["detected_all_seeds"], 0.0)


class BenchmarkTests(unittest.TestCase):
    def test_cases_are_well_formed(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 10)
        for c in cases:
            self.assertIn(c["kind"], ("defect", "clean"))
            self.assertIn(c["context_needed"], ("local", "same_file", "cross_file"))
            diff = Path(c["diff_path"]).read_text()
            self.assertTrue(diff.startswith("diff --git"), c["id"])
            if c["kind"] == "defect":
                self.assertTrue(c["defect"]["locations"], c["id"])
                if c["context_needed"] != "local":
                    self.assertTrue(c["evidence"], c["id"])


if __name__ == "__main__":
    unittest.main()
