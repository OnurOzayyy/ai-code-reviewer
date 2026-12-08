"""Run one review: B0 (diff only), B1 (diff + fixed retrieval) or B2 (diff + agentic retrieval).

All configurations use the same model, system prompt, rules and output
contract; only the repository context differs. B2 runs a read-only tool loop
(reviewer.agent): ``b2`` masks old file reads when its context budget is full,
``b2-nomask`` is the ablation without masking, and ``b2-explore`` must make a few
tool calls before it may answer. Every step is written to a
local JSONL trace (an event log), which never leaves the machine.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from reviewer import prompts
from reviewer.agent import AgentConfig, run_agent
from reviewer.findings import Finding, ParseError, parse_findings
from reviewer.retrieval import RetrievalConfig, approx_tokens, retrieve_context
from reviewer.verify import verify_all

CONFIGS = ("b0", "b1", "b2", "b2-nomask", "b2-explore")
EXPLORE_MIN_TOOL_CALLS = 3  # b2-explore: read the change, search its callers, read one


@dataclass
class ReviewInput:
    repo: Path  # checkout of the repository with the change applied
    diff: str
    title: str = ""
    description: str = ""
    rules: str = ""


@dataclass
class ReviewResult:
    config: str
    findings: list[Finding]
    verification: list[str]  # one status per finding (see reviewer.verify)
    context_spans: list[dict] = field(default_factory=list)
    context_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0  # model time, summed over calls
    wall_s: float = 0.0
    model_calls: int = 0
    parse_failures: int = 0
    error: str | None = None
    # B2 only
    steps: int = 0  # tool calls
    tool_calls: list[dict] = field(default_factory=list)
    stop_reason: str = ""  # "answered" | "step_limit" | "budget" | "error"
    read_tokens: int = 0  # all tool output over the review (context_tokens is what was in view at the end)

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["findings"] = [f.to_dict() for f in self.findings]
        return d


class Trace:
    def __init__(self, path: Path | None):
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def log(self, event: str, **data) -> None:
        if self.path is None:
            return
        row = {"t": round(time.time(), 3), "event": event, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def review(
    inp: ReviewInput,
    config: str,
    lm,
    *,
    sample: int = 0,
    retrieval: RetrievalConfig | None = None,
    agent: AgentConfig | None = None,
    trace_path: Path | None = None,
    max_repairs: int = 1,
) -> ReviewResult:
    if config not in CONFIGS:
        raise ValueError(f"unknown config {config!r}; expected one of {CONFIGS}")
    trace = Trace(trace_path)
    start = time.monotonic()
    result = ReviewResult(config=config, findings=[], verification=[])

    if config.startswith("b2"):
        cfg = agent or AgentConfig()
        if config == "b2-nomask":
            cfg = replace(cfg, mask=False)
        elif config == "b2-explore" and not cfg.min_tool_calls:
            cfg = replace(cfg, min_tool_calls=EXPLORE_MIN_TOOL_CALLS)
        trace.log("agent_config", **cfg.__dict__)
        run_agent(inp, lm, result, trace, sample=sample, cfg=cfg)
        return _finish(inp, result, trace, start)

    context = None
    if config == "b1":
        context, spans = retrieve_context(inp.repo, inp.diff, retrieval)
        result.context_spans = [s.to_dict() for s in spans]
        result.context_tokens = approx_tokens(context)
        trace.log("retrieval", spans=result.context_spans, tokens=result.context_tokens)

    messages = [
        {"role": "system", "content": prompts.SYSTEM},
        {
            "role": "user",
            "content": prompts.user_prompt(
                title=inp.title, description=inp.description, diff=inp.diff, rules=inp.rules, context=context
            ),
        },
    ]
    for attempt in range(max_repairs + 1):
        completion = lm.complete(messages, sample=sample)
        result.model_calls += 1
        result.input_tokens += completion.input_tokens
        result.output_tokens += completion.output_tokens
        result.cost_usd += completion.cost_usd
        result.latency_s += completion.latency_s
        trace.log(
            "llm_call",
            attempt=attempt,
            model=completion.model,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            reasoning_tokens=completion.reasoning_tokens,
            cost_usd=completion.cost_usd,
            latency_s=completion.latency_s,
            cached=completion.cached,
            prompt=messages[-1]["content"] if attempt == 0 else None,
            reply=completion.text,
        )
        try:
            result.findings = parse_findings(completion.text)
            break
        except ParseError as exc:
            result.parse_failures += 1
            trace.log("parse_error", error=str(exc))
            if attempt == max_repairs:
                result.error = f"unparseable reply: {exc}"
                break
            messages = messages + [
                {"role": "assistant", "content": completion.text},
                {"role": "user", "content": prompts.REPAIR.format(error=exc)},
            ]

    return _finish(inp, result, trace, start)


def _finish(inp: ReviewInput, result: ReviewResult, trace: Trace, start: float) -> ReviewResult:
    result.verification = verify_all(inp.repo, result.findings, inp.diff)
    trace.log(
        "findings",
        findings=[f.to_dict() for f in result.findings],
        verification=result.verification,
    )
    result.wall_s = round(time.monotonic() - start, 3)
    return result
