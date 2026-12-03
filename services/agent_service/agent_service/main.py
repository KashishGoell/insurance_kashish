import json
import os
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.security import Principal, require_roles

from .harness.guardrails import InputRejected, redact
from .harness.loop import AgentHarness, action_out
from .harness.tools import REGISTRY, ToolContext
from .llm import LLMClient, get_llm
from .models import AgentRun, AgentSession, Base, PendingAction, ToolCallLog

db = Database(os.getenv("DATABASE_URL", "sqlite:///./agent.db"))
MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "8"))


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    yield


app = create_app("agent-service", lifespan=lifespan)
user_dep = require_roles("client", "admin")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: int | None = None


def _own_session(session: Session, session_id: int, principal: Principal) -> AgentSession:
    s = session.get(AgentSession, session_id)
    if not s or s.user_id != principal.id:
        raise HTTPException(404, "Session not found")
    return s


def _own_pending_action(session: Session, action_id: int, principal: Principal) -> PendingAction:
    action = session.get(PendingAction, action_id)
    if not action or action.user_id != principal.id:
        raise HTTPException(404, "Action not found")
    if action.status != "pending":
        raise HTTPException(409, f"Action is already {action.status}")
    return action


def _add_note(session: Session, session_id: int, note: str) -> None:
    s = session.get(AgentSession, session_id)
    s.pending_notes = [*(s.pending_notes or []), note]


@app.post("/api/agent/chat")
def chat(body: ChatIn, principal: Principal = Depends(user_dep), session: Session = Depends(db.session),
         llm: LLMClient = Depends(get_llm)):
    if body.session_id:
        agent_session = _own_session(session, body.session_id, principal)
    else:
        agent_session = AgentSession(user_id=principal.id, role=principal.role, title=body.message.strip()[:60],
                                     messages=[], pending_notes=[])
        session.add(agent_session)
        session.flush()
    try:
        result = AgentHarness(llm, REGISTRY, max_steps=MAX_STEPS).run(session, agent_session, principal, body.message)
    except InputRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    session.commit()
    return {"session_id": agent_session.id, "reply": result.reply, "tool_calls": result.tool_calls,
            "pending_actions": result.pending_actions, "stop_reason": result.stop_reason,
            "mode": getattr(llm, "mode", "")}


@app.get("/api/agent/sessions")
def list_sessions(principal: Principal = Depends(user_dep), session: Session = Depends(db.session)):
    rows = session.scalars(select(AgentSession).where(AgentSession.user_id == principal.id)
                           .order_by(AgentSession.id.desc())).all()
    return [{"id": s.id, "title": s.title, "created_at": s.created_at, "updated_at": s.updated_at} for s in rows]


@app.get("/api/agent/sessions/{session_id}")
def get_session(session_id: int, principal: Principal = Depends(user_dep), session: Session = Depends(db.session)):
    s = _own_session(session, session_id, principal)
    transcript = []
    for m in s.messages or []:
        texts = [b["text"] for b in m["content"] if b.get("type") == "text"
                 and not b["text"].startswith(("<user_context>", "[System note]"))]
        if texts:
            transcript.append({"role": m["role"], "text": "\n".join(texts)})
    actions = session.scalars(select(PendingAction).where(PendingAction.session_id == s.id)
                              .order_by(PendingAction.id)).all()
    return {"id": s.id, "title": s.title, "transcript": transcript, "actions": [action_out(a) for a in actions]}


@app.post("/api/agent/actions/{action_id}/confirm")
def confirm_action(action_id: int, principal: Principal = Depends(user_dep), session: Session = Depends(db.session)):
    action = _own_pending_action(session, action_id, principal)
    tool = REGISTRY.get(action.tool_name)
    if tool is None or principal.role not in tool.roles:
        raise HTTPException(403, "Action not permitted for your role")
    args = tool.input_model.model_validate(action.input)
    try:
        # Executed with the confirming user's *current* token: services re-check authorization
        action.result = redact(tool.handler(ToolContext(principal), args), keep_email=principal.email)
        action.status = "executed"
        outcome = "was confirmed by the user and executed. Result"
    except HTTPException as exc:
        action.result = {"error": exc.detail, "status_code": exc.status_code}
        action.status = "failed"
        outcome = "was confirmed by the user but failed. Error"
    note = (f"[System note] Action {action.id} ({action.tool_name}) {outcome}: "
            f"{json.dumps(action.result, default=str)[:2000]}")
    _add_note(session, action.session_id, note)
    session.commit()
    return action_out(action)


@app.post("/api/agent/actions/{action_id}/reject")
def reject_action(action_id: int, principal: Principal = Depends(user_dep), session: Session = Depends(db.session)):
    action = _own_pending_action(session, action_id, principal)
    action.status = "rejected"
    _add_note(session, action.session_id,
              f"[System note] The user rejected action {action.id} ({action.tool_name}); it was not executed.")
    session.commit()
    return action_out(action)


@app.get("/api/agent/runs")
def list_runs(limit: int = 100, _: Principal = Depends(require_roles("admin")),
              session: Session = Depends(db.session)):
    runs = session.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(min(limit, 500))).all()
    calls: dict[int, list] = {}
    if runs:
        for c in session.scalars(select(ToolCallLog).where(ToolCallLog.run_id.in_([r.id for r in runs]))
                                 .order_by(ToolCallLog.id)):
            calls.setdefault(c.run_id, []).append(
                {"tool_name": c.tool_name, "input": c.input, "output_preview": c.output_preview,
                 "is_error": c.is_error, "duration_ms": c.duration_ms})
    return [{"id": r.id, "session_id": r.session_id, "user_id": r.user_id, "role": r.role, "model": r.model,
             "mode": r.mode, "stop_reason": r.stop_reason, "steps": r.steps, "input_tokens": r.input_tokens,
             "output_tokens": r.output_tokens, "latency_ms": r.latency_ms, "error": r.error,
             "injection_flags": r.injection_flags, "created_at": r.created_at, "tool_calls": calls.get(r.id, [])}
            for r in runs]
