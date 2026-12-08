"""B2: agentic retrieval. The model explores the repository with read-only tools in a ReAct loop.

The model starts from the same merge request, rules and diff as B0. On each turn it
replies with one JSON object: either a tool call or the final findings in the shared
output contract. The tools are read-only and confined to the checkout:

* ``search_code(pattern, path=None, regex=False)``: ``git grep`` with capped output
* ``read_file(path, start=1, end=None)``: numbered lines, at most ``max_read_lines`` per call
* ``list_dir(path=".")``: the entries of one directory

Two budgets bound a review. The step limit caps tool calls. The context budget caps
the tokens of tool output in view at once, and it is B1's 12K, so B1 and B2 differ in
how the context is chosen, not in how much of it there is. With masking (config
``b2``), the oldest ``read_file`` results are replaced by a one-line note when the next
result would not fit, so the agent can keep exploring (observation masking, as in
Lindenbauer et al., 2025). Without masking (``b2-nomask``), a result that does not fit
is truncated, and the agent must answer once the budget is full. ``b2-explore`` is
``b2`` with a minimum number of successful tool calls before the agent may answer: an
earlier answer gets a reminder instead of being accepted, and after ``max_repairs``
reminders the answer is accepted and the review is marked ``answered_early``.

Every file span the agent reads is recorded in ``context_spans``, so the grader's
"evidence in context" check (RQ3: retrieval miss or reasoning miss) applies to B2 too.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from reviewer import prompts
from reviewer.findings import ParseError, extract_json, parse_findings
from reviewer.retrieval import approx_tokens


@dataclass
class AgentConfig:
    max_steps: int = 10  # tool calls per review
    budget_tokens: int = 12000  # tokens of tool output in view at once (B1's budget)
    mask: bool = True  # replace the oldest read_file results when the budget is full
    max_read_lines: int = 150
    max_search_hits: int = 30
    max_list_entries: int = 200
    max_repairs: int = 2  # consecutive unusable replies before the review fails
    min_room_tokens: int = 200  # with less budget than this left, the agent must answer
    min_tool_calls: int = 0  # b2-explore: successful tool calls required before the agent may answer


class ToolError(ValueError):
    """A tool call the agent can fix: shown to it as the tool's result."""


TOOL_ARGS = {
    "search_code": ("pattern", "path", "regex"),
    "read_file": ("path", "start", "end"),
    "list_dir": ("path",),
}


class RepoTools:
    """Read-only tools over one checkout. Nothing here writes, runs code from the repository or uses the network."""

    def __init__(self, repo: Path, cfg: AgentConfig):
        self.repo = Path(repo).resolve()
        self.cfg = cfg

    def call(self, name: str, args) -> tuple[str, dict]:
        """Run a tool; return (text shown to the model, metadata). Raises ToolError for a bad call."""
        if name not in TOOL_ARGS:
            raise ToolError(f"unknown tool {name!r}; the tools are {', '.join(TOOL_ARGS)}")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolError('"args" must be an object')
        unknown = sorted(set(args) - set(TOOL_ARGS[name]))
        if unknown:
            raise ToolError(f"{name} has no argument(s) {unknown}; it takes {list(TOOL_ARGS[name])}")
        try:
            return getattr(self, name)(**args)
        except TypeError as exc:  # a required argument is missing
            raise ToolError(f"bad arguments for {name}: {exc}") from exc
        except (OSError, subprocess.SubprocessError) as exc:
            raise ToolError(f"{name} failed: {exc}") from exc

    def _path(self, rel) -> Path:
        rel = str(rel if rel is not None else ".").strip() or "."
        p = Path(rel)
        if p.is_absolute():
            raise ToolError("use a path relative to the repository root")
        if ".git" in p.parts:
            raise ToolError(".git is not readable")
        full = (self.repo / p).resolve()  # resolves ".." and symlinks
        if full != self.repo and self.repo not in full.parents:
            raise ToolError("that path is outside the repository")
        return full

    def _rel(self, full: Path) -> str:
        return full.relative_to(self.repo).as_posix() if full != self.repo else "."

    def search_code(self, pattern, path=None, regex=False) -> tuple[str, dict]:
        pattern = str(pattern or "")
        if not pattern.strip():
            raise ToolError("pattern is empty")
        cmd = ["git", "grep", "-n", "-I", "--untracked", "--no-color", "-E" if regex else "-F", "-e", pattern]
        if path:
            cmd += ["--", self._rel(self._path(path))]
        proc = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True, timeout=30)
        if proc.returncode not in (0, 1):  # 1 means no match
            raise ToolError(f"git grep failed: {proc.stderr.strip()[:200]}")
        hits = [line for line in proc.stdout.splitlines() if line.strip()]
        shown = [h if len(h) <= 200 else h[:200] + " ..." for h in hits[: self.cfg.max_search_hits]]
        head = f"{len(hits)} matching lines"
        if len(hits) > len(shown):
            head += f"; showing the first {len(shown)} (narrow the pattern or give a path)"
        return "\n".join([head] + shown), {"hits": len(hits), "summary": head}

    def read_file(self, path, start=1, end=None) -> tuple[str, dict]:
        full = self._path(path)
        if not full.is_file():
            raise ToolError(f"{path} is not a file; use list_dir or search_code to find it")
        rel = self._rel(full)
        lines = full.read_text(encoding="utf-8", errors="replace").splitlines()
        try:
            lo = max(1, int(start if start not in (None, "") else 1))
            want = int(end) if end not in (None, "") else lo + self.cfg.max_read_lines - 1
        except (TypeError, ValueError) as exc:
            raise ToolError("start and end must be integers") from exc
        if lo > len(lines):
            raise ToolError(f"{rel} has only {len(lines)} lines")
        if want < lo:
            raise ToolError("end is before start")
        hi = min(want, len(lines), lo + self.cfg.max_read_lines - 1)
        head = f"### {rel} lines {lo}-{hi} of {len(lines)}"
        if hi < min(want, len(lines)):
            head += f" (at most {self.cfg.max_read_lines} lines per call)"
        body = "\n".join(f"{n:>5} {lines[n - 1]}" for n in range(lo, hi + 1))
        return head + "\n" + body, {"file": rel, "start": lo, "end": hi, "summary": f"{rel} lines {lo}-{hi}"}

    def list_dir(self, path=".") -> tuple[str, dict]:
        full = self._path(path)
        if not full.is_dir():
            raise ToolError(f"{path} is not a directory")
        entries = sorted(
            (e for e in full.iterdir() if e.name not in (".git", "__pycache__")),
            key=lambda e: (not e.is_dir(), e.name),
        )
        names = [e.name + ("/" if e.is_dir() else "") for e in entries]
        shown = names[: self.cfg.max_list_entries]
        head = f"{self._rel(full)}: {len(names)} entries"
        if len(names) > len(shown):
            head += f"; showing the first {len(shown)}"
        return "\n".join([head] + shown), {"entries": len(names), "summary": head}


@dataclass
class _Observation:
    step: int
    tool: str
    text: str
    tokens: int
    meta: dict = field(default_factory=dict)
    status: str = ""
    masked: bool = False

    def stub(self) -> str:
        m = self.meta
        return (f"[masked to stay within the context budget: read_file {m['file']} lines {m['start']}-{m['end']}. "
                "Call read_file again if you need these lines.]")

    def visible_tokens(self) -> int:
        return approx_tokens(self.stub()) if self.masked else self.tokens

    def render(self) -> str:
        body = self.stub() if self.masked else self.text
        return f'<tool_result step="{self.step}" tool="{self.tool}">\n{body}\n</tool_result>\n{self.status}'


def _truncate(text: str, max_tokens: int) -> str:
    out, used = [], 0
    for line in text.splitlines():
        cost = approx_tokens(line + "\n")
        if used + cost > max_tokens:
            break
        out.append(line)
        used += cost
    return "\n".join(out)


def _classify(text: str):
    """("tool", name, args, thought) | ("final", None, None, None) | ("bad", error, None, None)."""
    try:
        data = extract_json(text)
    except ParseError as exc:
        return "bad", str(exc), None, None
    if isinstance(data, dict) and "tool" in data:
        return "tool", str(data["tool"]), data.get("args", {}), str(data.get("thought", ""))
    if isinstance(data, list) or (isinstance(data, dict) and "findings" in data):
        return "final", None, None, None
    return "bad", 'expected a tool call {"tool": ..., "args": {...}} or the findings object {"findings": [...]}', None, None


def run_agent(inp, lm, result, trace, *, sample: int = 0, cfg: AgentConfig | None = None) -> None:
    """Run the B2 loop for one review and fill ``result`` (findings, tokens, tool calls, spans)."""
    cfg = cfg or AgentConfig()
    tools = RepoTools(inp.repo, cfg)
    system = prompts.SYSTEM + "\n\n" + prompts.agent_instructions(
        max_steps=cfg.max_steps, budget_tokens=cfg.budget_tokens, mask=cfg.mask,
        max_read_lines=cfg.max_read_lines, max_search_hits=cfg.max_search_hits, min_tool_calls=cfg.min_tool_calls)
    user = prompts.user_prompt(title=inp.title, description=inp.description, diff=inp.diff, rules=inp.rules,
                               context=None, closing=prompts.AGENT_CLOSING)
    turns: list[tuple[str, object]] = []  # (assistant reply, _Observation or a plain-text note)
    observations: list[_Observation] = []
    steps = repairs = 0
    explored = nudges = 0  # successful tool calls; reminders sent for answering too early
    forced = ""  # why the agent must answer now: "step_limit" or "budget"

    def visible() -> int:
        return sum(o.visible_tokens() for o in observations)

    def floor() -> int:
        """Tokens in view if every read_file result were masked: what masking cannot free."""
        return sum(approx_tokens(o.stub()) if o.tool == "read_file" and "file" in o.meta else o.visible_tokens()
                   for o in observations)

    def build() -> list[dict]:
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for reply, feedback in turns:
            msgs.append({"role": "assistant", "content": reply})
            msgs.append({"role": "user", "content": feedback.render() if isinstance(feedback, _Observation) else feedback})
        return msgs

    while True:
        completion = lm.complete(build(), sample=sample)
        result.model_calls += 1
        result.input_tokens += completion.input_tokens
        result.output_tokens += completion.output_tokens
        result.cost_usd += completion.cost_usd
        result.latency_s += completion.latency_s
        trace.log("llm_call", call=result.model_calls, model=completion.model, input_tokens=completion.input_tokens,
                  output_tokens=completion.output_tokens, reasoning_tokens=completion.reasoning_tokens,
                  cost_usd=completion.cost_usd, latency_s=completion.latency_s, cached=completion.cached,
                  prompt=user if result.model_calls == 1 else None, reply=completion.text)

        kind, a, b, thought = _classify(completion.text)
        if kind == "final":
            try:
                findings = parse_findings(completion.text)
            except ParseError as exc:
                error = str(exc)
            else:
                early = explored < cfg.min_tool_calls and not forced
                if early and nudges < cfg.max_repairs:
                    nudges += 1
                    trace.log("early_answer", explored=explored, required=cfg.min_tool_calls)
                    turns.append((completion.text, prompts.AGENT_EXPLORE.format(done=explored, need=cfg.min_tool_calls)))
                    continue
                result.findings = findings
                result.stop_reason = forced or ("answered_early" if early else "answered")
                break
        elif kind == "tool" and forced:
            error = "no tool calls are left"
        elif kind == "tool":
            repairs = 0
            steps += 1
            try:
                text, meta = tools.call(a, b)
                error_text = None
            except ToolError as exc:
                text, meta, error_text = f"error: {exc}", {"summary": f"error: {exc}"}, str(exc)
            obs = _Observation(step=steps, tool=a, text=text, tokens=approx_tokens(text), meta=meta)
            room = cfg.budget_tokens - visible()
            if obs.tokens > room and cfg.mask:
                for old in observations:  # oldest first
                    if old.tool == "read_file" and "file" in old.meta and not old.masked:
                        old.masked = True
                        trace.log("mask", step=old.step, file=old.meta["file"], start=old.meta["start"], end=old.meta["end"])
                        room = cfg.budget_tokens - visible()
                        if obs.tokens <= room:
                            break
            if obs.tokens > room:
                note = "[truncated: the context budget is full]"
                keep = _truncate(text, room - approx_tokens(note) - 1)
                obs.text = f"{keep}\n{note}" if keep else note
                obs.tokens = approx_tokens(obs.text)
                meta["truncated"] = True
            observations.append(obs)
            if error_text is None:
                explored += 1
            if "file" in meta:
                result.context_spans.append({"file": meta["file"], "start": meta["start"], "end": meta["end"],
                                             "reason": f"read_file:step{steps}"})
            result.tool_calls.append({"step": steps, "tool": a, "args": b, "thought": thought,
                                      "summary": meta.get("summary", ""), "tokens": obs.tokens, "error": error_text,
                                      "truncated": bool(meta.get("truncated"))})
            if steps >= cfg.max_steps:
                forced = "step_limit"
            elif meta.get("truncated") or cfg.budget_tokens - (floor() if cfg.mask else visible()) < cfg.min_room_tokens:
                forced = "budget"  # a truncated result means the budget is full
            obs.status = f"Context in view: {visible():,} of {cfg.budget_tokens:,} tokens. Tool calls left: {cfg.max_steps - steps}."
            if forced:
                obs.status += " You cannot call more tools: reply now with the findings JSON object."
            elif explored < cfg.min_tool_calls:
                obs.status += f" Make at least {cfg.min_tool_calls - explored} more successful tool call(s) before you answer."
            trace.log("tool_call", step=steps, tool=a, args=b, thought=thought, observation=obs.text,
                      tokens=obs.tokens, error=error_text, visible_tokens=visible(), forced=forced or None)
            turns.append((completion.text, obs))
            continue
        else:
            error = a

        result.parse_failures += 1
        repairs += 1
        trace.log("parse_error", error=error)
        if repairs > cfg.max_repairs:
            result.error = f"unusable reply: {error}"
            result.stop_reason = "error"
            break
        note = prompts.AGENT_REPAIR.format(error=error)
        if forced:
            note += " You cannot call more tools: reply with the findings JSON object."
        turns.append((completion.text, note))

    result.steps = steps
    result.context_tokens = visible()
    result.read_tokens = sum(o.tokens for o in observations)
    masked = {o.step for o in observations if o.masked}
    for call in result.tool_calls:
        call["masked"] = call["step"] in masked
    trace.log("agent_end", steps=steps, stop_reason=result.stop_reason, context_tokens=result.context_tokens,
              read_tokens=result.read_tokens, masked_steps=sorted(masked))
