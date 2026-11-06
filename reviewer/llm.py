"""Chat-completion client for OpenRouter, with a disk cache, a cost ledger and a budget stop.

    lm = LM()                                   # REVIEWER_MODEL or the default
    reply = lm.complete(messages, sample=0)     # -> Completion(text, usage...)

* Cache: every reply is stored under ``.cache/lm/`` keyed on the model, the
  settings, the messages and ``sample``. Re-running an unchanged experiment is
  free; a different ``sample`` index is a new, independent call, which is how
  repeated runs (seeds) get distinct samples.
* Ledger: every call that reaches the provider is appended to
  ``.cache/ledger.jsonl`` with token counts, cost and latency.
* Budget: if ``REVIEWER_BUDGET_USD`` is set, ``BudgetExceeded`` is raised
  instead of making a call once the ledger total reaches it.

``ScriptedLM`` replays fixed replies for the deterministic tests and never
touches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-6-luna"

# USD per 1M tokens (input, cached input, output). Fallback only: OpenRouter
# reports the exact cost of each call, and the ledger records that.
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6-sol": (2.00, 0.20, 10.00),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5-mini": (0.25, 0.025, 2.00),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
}

Message = dict  # {"role": "system" | "user" | "assistant", "content": str}


class BudgetExceeded(RuntimeError):
    """Raised instead of calling the provider once the spend cap is reached."""


class LMError(RuntimeError):
    """The provider returned an error or an unusable response."""


@dataclass
class Completion:
    text: str
    model: str
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    cached: bool = False  # served from the local disk cache (no paid call)
    extra: dict = field(default_factory=dict)


def load_env(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env into os.environ (existing values win)."""
    path = path or REPO_ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _cache_dir() -> Path:
    return Path(os.environ.get("REVIEWER_CACHE_DIR", REPO_ROOT / ".cache"))


_ledger_lock = threading.Lock()


def read_ledger() -> list[dict]:
    path = _cache_dir() / "ledger.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def total_spend() -> float:
    return sum(row.get("cost_usd", 0.0) for row in read_ledger())


def fallback_cost(model: str, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    price = PRICES.get(model.rsplit("/", 1)[-1])
    if price is None:
        return 0.0
    p_in, p_cached, p_out = price
    fresh = max(input_tokens - cached_tokens, 0)
    return (fresh * p_in + cached_tokens * p_cached + output_tokens * p_out) / 1_000_000


class LM:
    def __init__(
        self,
        model: str | None = None,
        *,
        max_tokens: int = 8000,
        reasoning_effort: str | None = None,
        json_mode: bool | None = None,
        timeout_s: float = 180.0,
        retries: int = 3,
    ):
        load_env()
        self.model = model or os.environ.get("REVIEWER_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens
        effort = reasoning_effort or os.environ.get("REVIEWER_REASONING_EFFORT", "low")
        self.reasoning_effort = None if effort == "none" else effort
        # JSON mode is on unless REVIEWER_JSON_MODE=0 (for models whose provider rejects
        # response_format; parse_findings also accepts fenced or surrounded JSON).
        self.json_mode = json_mode if json_mode is not None else os.environ.get("REVIEWER_JSON_MODE", "1") != "0"
        self.timeout_s = timeout_s
        self.retries = retries

    def _payload(self, messages: list[Message]) -> dict:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "usage": {"include": True},  # OpenRouter: report the exact cost
        }
        if self.reasoning_effort:
            payload["reasoning"] = {"effort": self.reasoning_effort}
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def complete(self, messages: list[Message], *, sample: int = 0) -> Completion:
        payload = self._payload(messages)
        key_src = json.dumps({"payload": payload, "sample": sample}, sort_keys=True)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        cache_path = _cache_dir() / "lm" / f"{key}.json"
        if cache_path.exists():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            data["cached"] = True
            return Completion(**data)

        budget = os.environ.get("REVIEWER_BUDGET_USD")
        if budget and total_spend() >= float(budget):
            raise BudgetExceeded(f"Ledger total has reached REVIEWER_BUDGET_USD={budget}.")
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise LMError("OPENROUTER_API_KEY is not set. Copy .env.example to .env and fill it in.")

        start = time.monotonic()
        body = self._post(payload, api_key)
        latency = time.monotonic() - start

        try:
            choice = body["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LMError(f"Unexpected response: {json.dumps(body)[:500]}") from exc
        if choice.get("finish_reason") == "length":
            raise LMError(f"{self.model} stopped at max_tokens={self.max_tokens}.")

        usage = body.get("usage") or {}
        input_tokens = usage.get("prompt_tokens", 0) or 0
        output_tokens = usage.get("completion_tokens", 0) or 0
        cached_tokens = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
        reasoning_tokens = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
        cost = usage.get("cost")
        if cost is None:
            cost = fallback_cost(self.model, input_tokens, cached_tokens, output_tokens)

        completion = Completion(
            text=text,
            model=body.get("model", self.model),
            input_tokens=input_tokens,
            cached_tokens=cached_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
            cost_usd=float(cost),
            latency_s=round(latency, 3),
        )
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(asdict(completion)), encoding="utf-8")
        row = {k: v for k, v in asdict(completion).items() if k not in ("text", "extra", "cached")}
        row["time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        with _ledger_lock:
            with open(_cache_dir() / "ledger.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        return completion

    def _post(self, payload: dict, api_key: str) -> dict:
        request = urllib.request.Request(
            OPENROUTER_URL,
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(self.retries):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_s) as resp:
                    return json.loads(resp.read().decode())
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")[:500]
                last_error = LMError(f"HTTP {exc.code} from OpenRouter: {detail}")
                if exc.code not in (408, 429, 500, 502, 503, 504):
                    raise last_error from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
            time.sleep(2 ** attempt)
        raise LMError(f"OpenRouter call failed after {self.retries} attempts: {last_error}")


class ScriptedLM:
    """Drop-in fake for tests: replays replies in order and records the prompts."""

    def __init__(self, replies: list[str], model: str = "scripted"):
        self.replies = list(replies)
        self.model = model
        self.calls: list[list[Message]] = []

    def complete(self, messages: list[Message], *, sample: int = 0) -> Completion:
        self.calls.append(messages)
        if not self.replies:
            raise LMError("ScriptedLM has no replies left.")
        text = self.replies.pop(0)
        chars = sum(len(m["content"]) for m in messages)
        return Completion(text=text, model=self.model, input_tokens=chars // 4, output_tokens=len(text) // 4)


if __name__ == "__main__":
    rows = read_ledger()
    print(f"{len(rows)} paid calls, ${sum(r.get('cost_usd', 0) for r in rows):.4f} total")
