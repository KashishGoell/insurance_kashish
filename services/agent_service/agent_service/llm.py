"""Model layer: the "model" half of agent = model + harness.

`AnthropicLLM` calls Claude; `MockLLM` lets the app run with no API key (demos, CI);
`ScriptedLLM` replays canned responses for tests and offline evals.
All three expose `create(system=, tools=, messages=)` and return an object with
`.content` (blocks with `.type` / `.model_dump()`), `.stop_reason`, `.usage`, `.model`.
"""
import copy
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any, Protocol

AGENT_MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")
AGENT_EFFORT = os.getenv("AGENT_EFFORT", "medium")
MAX_TOKENS = int(os.getenv("AGENT_MAX_TOKENS", "16000"))


class LLMError(Exception):
    """Model call failed after the SDK's own retries."""


class LLMClient(Protocol):
    mode: str

    def create(self, *, system: list[dict], tools: list[dict], messages: list[dict]) -> Any: ...


# --- lightweight response objects (mirror the SDK shapes the harness reads) ---

@dataclass
class Block:
    type: str
    text: str | None = None
    id: str | None = None
    name: str | None = None
    input: dict | None = None

    def model_dump(self, **_: Any) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Response:
    content: list[Block]
    stop_reason: str
    model: str = "mock"
    usage: Usage = field(default_factory=Usage)
    stop_details: dict | None = None


def text(t: str) -> Block:
    return Block(type="text", text=t)


def tool_use(name: str, input: dict, id: str | None = None) -> Block:
    return Block(type="tool_use", id=id or f"toolu_{uuid.uuid4().hex[:12]}", name=name, input=input)


def response(blocks: list[Block], stop_reason: str = "end_turn") -> Response:
    return Response(content=blocks, stop_reason=stop_reason)


# --- Claude ---

class AnthropicLLM:
    mode = "live"

    def __init__(self, model: str = AGENT_MODEL, effort: str = AGENT_EFFORT):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def create(self, *, system: list[dict], tools: list[dict], messages: list[dict]):
        a = self._anthropic
        try:
            return self.client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort},
                # Server-side refusal fallback: a classifier decline is retried on
                # Anthropic's recommended fallback model inside the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=system,
                tools=tools,
                messages=messages,
            )
        except a.RateLimitError as exc:
            raise LLMError("Claude API rate limit reached") from exc
        except a.APIStatusError as exc:
            raise LLMError(f"Claude API error {exc.status_code}") from exc
        except a.APIConnectionError as exc:
            raise LLMError("Claude API unreachable") from exc


# --- Mock (no key) ---

_ROUTES = {
    "client": [
        (("polic", "coverage i have"), "list_my_policies"),
        (("claim",), "list_my_claims"),
        (("invoice", "bill", "pay", "owe"), "list_my_invoices"),
        (("product", "quote", "insurance", "cover"), "list_products"),
    ],
    "admin": [
        (("stat", "overview", "portfolio", "kpi"), "claims_stats"),
        (("claim", "queue", "review"), "list_claims"),
        (("polic",), "policy_stats"),
        (("bill", "revenue", "premium", "payout"), "billing_stats"),
    ],
}
_LABEL_KEYS = ("policy_number", "claim_number", "invoice_number", "quote_number", "code", "name")


class MockLLM:
    """Deterministic keyword router so the whole stack works without an API key."""

    mode = "mock"

    def create(self, *, system: list[dict], tools: list[dict], messages: list[dict]) -> Response:
        last = messages[-1]
        results = [b for b in last["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
        if results:
            return response([text(self._summarize(results[0]))])

        available = {t["name"] for t in tools}
        role = "admin" if "decide_claim" in available else "client"
        user_text = self._last_user_text(last).lower()
        for keywords, tool in _ROUTES[role]:
            if tool in available and any(k in user_text for k in keywords):
                return response([text("Let me look that up."), tool_use(tool, {})], "tool_use")
        topics = "your policies, claims, invoices or our products" if role == "client" else \
            "the claims queue, claims/policy/billing stats"
        return response([text(f"[mock mode] Hi! I can help with {topics}. What would you like to see?")])

    @staticmethod
    def _last_user_text(message: dict) -> str:
        texts = [b["text"] for b in message["content"] if b.get("type") == "text"
                 and not b["text"].startswith(("<user_context>", "[System note]"))]
        return texts[-1] if texts else ""

    @staticmethod
    def _summarize(result: dict) -> str:
        content = result.get("content", "")
        if result.get("is_error"):
            return f"[mock mode] That lookup failed: {content}"
        match = re.search(r"(\[.*\]|\{.*\})", content, re.DOTALL)
        try:
            data = json.loads(match.group(1)) if match else None
        except ValueError:
            data = None
        if isinstance(data, list):
            if not data:
                return "[mock mode] I found no records."
            labels = []
            for item in data[:5]:
                if isinstance(item, dict):
                    label = next((str(item[k]) for k in _LABEL_KEYS if k in item), f"#{item.get('id', '?')}")
                    labels.append(f"{label} ({item['status']})" if "status" in item else label)
            return f"[mock mode] I found {len(data)} record(s): " + ", ".join(labels)
        if isinstance(data, dict):
            facts = [f"{k}: {v}" for k, v in data.items() if isinstance(v, (str, int, float))][:6]
            return "[mock mode] Here's what I found — " + "; ".join(facts)
        return "[mock mode] I looked that up but couldn't parse the result."


# --- Scripted (tests / offline evals) ---

class ScriptedLLM:
    mode = "scripted"

    def __init__(self, responses: list[Response]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs) -> Response:
        self.calls.append(copy.deepcopy(kwargs))
        if not self.responses:
            raise AssertionError("ScriptedLLM ran out of responses")
        return self.responses.pop(0)


@lru_cache
def _default_llm() -> LLMClient:
    mode = os.getenv("AGENT_MODE", "auto")
    has_key = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if mode == "mock" or (mode == "auto" and not has_key):
        return MockLLM()
    return AnthropicLLM()


def get_llm() -> LLMClient:
    """FastAPI dependency; override in tests via app.dependency_overrides."""
    return _default_llm()
