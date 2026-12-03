"""The agent loop.

Why a manual loop instead of the SDK tool runner: every step needs harness-level control —
role-scoped tool authorization, confirmation gating of write actions (the tool is *not* run;
a PendingAction is queued), PII redaction of tool output before the model sees it, per-call
audit rows, and step/tool-call budgets. The loop keeps the conversation append-only: earlier
turns are never edited or reordered, so thinking blocks stay valid when replayed (preserved
thinking) and the cached prefix keeps hitting.
"""
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from insurance_common.security import Principal

from ..context.prompts import build_system, user_context_block
from ..llm import LLMClient, LLMError
from ..models import AgentRun, AgentSession, PendingAction, ToolCallLog
from .guardrails import check_user_input, injection_flags, redact, wrap_tool_result
from .tools import REGISTRY, ToolContext, ToolRegistry

log = logging.getLogger(__name__)

REFUSAL_REPLY = ("I'm not able to help with that request. I can help with your policies, quotes, "
                 "claims and invoices — or connect you with a human agent.")
ERROR_REPLY = "Sorry — the assistant is temporarily unavailable. Please try again in a moment."
MAX_STEPS_REPLY = ("I've reached the number of steps I can take for one message. "
                   "Here's where I got to — ask me to continue if you need more.")


@dataclass
class RunResult:
    reply: str
    stop_reason: str
    run_id: int
    steps: int
    tool_calls: list[dict] = field(default_factory=list)
    pending_actions: list[dict] = field(default_factory=list)


def action_out(a: PendingAction) -> dict:
    return {"id": a.id, "session_id": a.session_id, "tool_name": a.tool_name, "input": a.input,
            "summary": a.summary, "status": a.status, "result": a.result,
            "created_at": a.created_at.isoformat() if a.created_at else None}


def _text_of(blocks: list[dict]) -> str:
    return "\n".join(b["text"] for b in blocks if b.get("type") == "text" and b.get("text")).strip()


class AgentHarness:
    def __init__(self, llm: LLMClient, registry: ToolRegistry = REGISTRY, max_steps: int = 8,
                 max_tool_calls: int = 16):
        self.llm = llm
        self.registry = registry
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls

    def run(self, db: Session, session: AgentSession, principal: Principal, user_text: str) -> RunResult:
        user_text = check_user_input(user_text)
        started = time.perf_counter()
        role = session.role
        messages: list[dict] = list(session.messages or [])

        # New user turn: platform context on the first turn only, then any action notes, then the user's text
        content: list[dict] = []
        if not messages:
            content.append(user_context_block(principal))
        content += [{"type": "text", "text": note} for note in (session.pending_notes or [])]
        content.append({"type": "text", "text": user_text})
        messages.append({"role": "user", "content": content})
        session.pending_notes = []

        run = AgentRun(session_id=session.id, user_id=principal.id, role=role, mode=getattr(self.llm, "mode", ""),
                       injection_flags=injection_flags(user_text))
        db.add(run)
        db.flush()

        system = build_system(role)
        tools = self.registry.api_tools(role)
        tool_calls: list[dict] = []
        pending: list[dict] = []
        reply, stop_reason, steps = "", "", 0

        while True:
            if steps >= self.max_steps:
                stop_reason, reply = "max_steps", MAX_STEPS_REPLY
                messages.append({"role": "assistant", "content": [{"type": "text", "text": reply}]})
                break
            steps += 1
            try:
                resp = self.llm.create(system=system, tools=tools, messages=messages)
            except LLMError as exc:
                log.error("LLM call failed: %s", exc)
                run.error = str(exc)
                stop_reason, reply = "error", ERROR_REPLY
                messages.append({"role": "assistant", "content": [{"type": "text", "text": reply}]})
                break

            usage = getattr(resp, "usage", None)
            run.input_tokens += getattr(usage, "input_tokens", 0) or 0
            run.output_tokens += getattr(usage, "output_tokens", 0) or 0
            run.model = getattr(resp, "model", "") or run.model
            blocks = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
            stop_reason = resp.stop_reason or ""

            if stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": blocks})
                messages.append({"role": "user", "content": self._run_tools(
                    db, session, run, principal, resp.content, tool_calls, pending)})
                continue

            if stop_reason == "refusal":
                # Discard partial output; the newest turn becomes the safe reply
                reply = REFUSAL_REPLY
                blocks = [{"type": "text", "text": reply}]
            else:
                # A non-tool_use turn can't leave unanswered tool_use blocks behind
                blocks = [b for b in blocks if b.get("type") != "tool_use"]
                reply = _text_of(blocks)
                if stop_reason == "max_tokens":
                    reply = (reply + "\n\n[Response truncated]").strip()
                if not reply:
                    reply = "(no response)"
                    blocks.append({"type": "text", "text": reply})
            messages.append({"role": "assistant", "content": blocks})
            break

        session.messages = messages
        run.stop_reason, run.steps = stop_reason, steps
        run.latency_ms = int((time.perf_counter() - started) * 1000)
        db.flush()
        return RunResult(reply, stop_reason, run.id, steps, tool_calls, pending)

    def _run_tools(self, db: Session, session: AgentSession, run: AgentRun, principal: Principal,
                   content: list[Any], tool_calls: list[dict], pending: list[dict]) -> list[dict]:
        """Execute every tool_use block; all results go back in ONE user message."""
        results = []
        ctx = ToolContext(principal)
        for block in content:
            if getattr(block, "type", None) != "tool_use":
                continue
            name, raw_input = block.name, block.input or {}
            started = time.perf_counter()
            is_error = False
            tool = self.registry.get(name)

            if tool is None or session.role not in tool.roles:
                is_error, out = True, f"Tool '{name}' is not available for your role."
            elif len(tool_calls) >= self.max_tool_calls:
                is_error, out = True, "Tool call budget for this message is exhausted. Answer with what you have."
            else:
                try:
                    args = tool.input_model.model_validate(raw_input)
                except ValidationError as exc:
                    is_error = True
                    out = "Invalid input: " + json.dumps(exc.errors(include_url=False, include_context=False),
                                                         default=str)
                else:
                    if tool.requires_confirmation:
                        action = PendingAction(session_id=session.id, user_id=principal.id, tool_name=name,
                                               input=args.model_dump(mode="json"), summary=tool.summary(args))
                        db.add(action)
                        db.flush()
                        pending.append(action_out(action))
                        out = (f"PENDING_USER_CONFIRMATION action_id={action.id}: {action.summary}. "
                               "The action has NOT been executed. Ask the user to review and confirm it in the app.")
                    else:
                        try:
                            data = redact(tool.handler(ctx, args), keep_email=principal.email)
                            out = wrap_tool_result(name, data)
                        except HTTPException as exc:
                            is_error, out = True, f"Tool error ({exc.status_code}): {exc.detail}"
                        except Exception:  # a broken tool must not crash the conversation
                            log.exception("tool %s crashed", name)
                            is_error, out = True, "Internal tool error."

            safe_input = redact(raw_input, keep_email=principal.email)
            db.add(ToolCallLog(run_id=run.id, tool_name=name, input=safe_input, output_preview=out[:500],
                               is_error=is_error, duration_ms=int((time.perf_counter() - started) * 1000)))
            tool_calls.append({"name": name, "input": safe_input, "is_error": is_error})
            result = {"type": "tool_result", "tool_use_id": block.id, "content": out}
            if is_error:
                result["is_error"] = True
            results.append(result)
        return results
