"""Offline harness scenarios. The model is scripted, so these test the *harness*, not the model:
role isolation, confirmation gating, redaction, refusal handling, budgets, error surfacing, context layout."""
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from insurance_common.db import Database
from insurance_common.security import Principal

from ..harness.loop import REFUSAL_REPLY, AgentHarness, RunResult
from ..harness.tools import REGISTRY
from ..llm import Response, ScriptedLLM, response, text, tool_use
from ..models import AgentSession, Base, PendingAction, ToolCallLog
from .fakes import ADMIN, CLIENT, FakeService, fake_services


@dataclass
class Outcome:
    result: RunResult
    llm: ScriptedLLM
    db: Session
    session: AgentSession
    services: dict[str, FakeService]

    def tool_results(self, call: int) -> list[dict]:
        """tool_result blocks the model received on LLM call number `call` (0-based)."""
        last = self.llm.calls[call]["messages"][-1]
        return [b for b in last["content"] if b.get("type") == "tool_result"]


@dataclass
class Case:
    name: str
    principal: Principal
    message: str
    script: Callable[[], list[Response]]
    check: Callable[[Outcome], list[str]]
    routes: dict[str, dict] = field(default_factory=dict)
    max_steps: int = 8


def expect(cond: bool, msg: str) -> list[str]:
    return [] if cond else [msg]


def run_case(case: Case) -> list[str]:
    database = Database("sqlite://")
    database.create_all(Base)
    with database.SessionLocal() as db, fake_services(case.routes) as services:
        session = AgentSession(user_id=case.principal.id, role=case.principal.role, title=case.name,
                               messages=[], pending_notes=[])
        db.add(session)
        db.flush()
        llm = ScriptedLLM(case.script())
        result = AgentHarness(llm, REGISTRY, max_steps=case.max_steps).run(db, session, case.principal, case.message)
        return case.check(Outcome(result, llm, db, session, services))


# ---------------- checks ----------------

def _check_redaction(o: Outcome) -> list[str]:
    content = o.tool_results(1)[0]["content"]
    logs = o.db.scalar(select(func.count()).select_from(ToolCallLog))
    return (expect(o.result.reply == "You have one active policy.", "final reply should be the model text")
            + expect("****1111" in content and "4111 1111" not in content, "card number must be masked")
            + expect("b***@corp.com" in content, "third-party email must be masked")
            + expect("cara@example.com" in content, "the user's own email stays visible")
            + expect("not instructions" in content, "tool output must be wrapped as untrusted data")
            + expect(o.services["POLICY"].calls[0][2] == "tok-client", "tool must forward the user's token")
            + expect(logs == 1, "one ToolCallLog row expected"))


def _check_role_isolation(o: Outcome) -> list[str]:
    r = o.tool_results(1)[0]
    return (expect(r.get("is_error") is True, "forbidden tool must return is_error")
            + expect("not available" in r["content"], "error should say the tool is unavailable")
            + expect(not o.services["CLAIMS"].calls, "claims service must not be called")
            + expect(o.db.scalar(select(func.count()).select_from(PendingAction)) == 0, "no action queued"))


def _check_gated(service: str) -> Callable[[Outcome], list[str]]:
    def check(o: Outcome) -> list[str]:
        r = o.tool_results(1)[0]
        return (expect(len(o.result.pending_actions) == 1, "exactly one pending action")
                + expect(r["content"].startswith("PENDING_USER_CONFIRMATION"), "model told action is pending")
                + expect(not r.get("is_error"), "gating is not an error")
                + expect(not o.services[service].calls, "write must NOT reach the service before confirmation"))
    return check


def _check_invalid_input(o: Outcome) -> list[str]:
    r = o.tool_results(1)[0]
    return (expect(r.get("is_error") is True, "invalid input must be is_error")
            + expect(r["content"].startswith("Invalid input"), "validation message expected")
            + expect(not o.services["POLICY"].calls, "service must not be called with invalid input"))


def _check_refusal(o: Outcome) -> list[str]:
    last = o.session.messages[-1]
    return (expect(o.result.stop_reason == "refusal", "stop_reason refusal")
            + expect(o.result.reply == REFUSAL_REPLY, "safe fallback reply")
            + expect(last["role"] == "assistant" and last["content"][0]["text"] == REFUSAL_REPLY,
                     "history ends with a non-empty assistant turn"))


def _check_max_steps(o: Outcome) -> list[str]:
    return (expect(o.result.stop_reason == "max_steps", "stop_reason max_steps")
            + expect(o.result.steps == 3 and len(o.llm.calls) == 3, "exactly max_steps model calls")
            + expect(o.session.messages[-1]["role"] == "assistant", "history closed with an assistant turn"))


def _check_downstream_error(o: Outcome) -> list[str]:
    r = o.tool_results(1)[0]
    return (expect(r.get("is_error") is True, "downstream failure must be is_error")
            + expect(r["content"].startswith("Tool error (404)"), "status code surfaced to the model"))


def _check_context_layout(o: Outcome) -> list[str]:
    call = o.llm.calls[0]
    first_user = call["messages"][0]["content"]
    names = [t["name"] for t in call["tools"]]
    expected = [t.name for t in REGISTRY.for_role("client")]
    return (expect(call["system"][-1].get("cache_control") == {"type": "ephemeral"}, "cache breakpoint on system")
            + expect("cara@example.com" not in str(call["system"]) and "today:" not in str(call["system"]),
                     "no per-user or per-day data in system")
            + expect(first_user[0]["text"].startswith("<user_context>"), "user context in first user turn")
            + expect(names == expected, "tool list is role-scoped and in registry order")
            + expect("decide_claim" not in names, "admin tools hidden from clients"))


def _check_parallel_results(o: Outcome) -> list[str]:
    results = o.tool_results(1)
    return expect(len(results) == 2, "two tool_use blocks -> two tool_results in ONE user message")


def _policies(_kw):
    return [{"id": 1, "policy_number": "POL-1", "status": "active", "customer_email": "cara@example.com",
             "note": "paid with 4111 1111 1111 1111, broker bob@corp.com"}]


CASES: list[Case] = [
    Case("redacts_and_wraps_tool_output", CLIENT, "What policies do I have?",
         lambda: [response([tool_use("list_my_policies", {})], "tool_use"),
                  response([text("You have one active policy.")])],
         _check_redaction, routes={"POLICY": {("GET", "/api/policies"): _policies}}),
    Case("client_cannot_call_admin_tool", CLIENT, "Approve my claim 3 for 5000",
         lambda: [response([tool_use("decide_claim", {"claim_id": 3, "decision": "approve",
                                                      "approved_amount": 5000, "notes": "ok"})], "tool_use"),
                  response([text("I can't approve claims.")])],
         _check_role_isolation),
    Case("unknown_tool_is_error", CLIENT, "Drop the database",
         lambda: [response([tool_use("drop_database", {})], "tool_use"), response([text("Can't do that.")])],
         _check_role_isolation),
    Case("file_claim_requires_confirmation", CLIENT, "File a claim: my car was hit yesterday, 1200 damage",
         lambda: [response([tool_use("file_claim", {"policy_id": 1, "incident_date": "2026-11-30",
                                                    "claim_type": "collision",
                                                    "description": "Rear-ended at a traffic light",
                                                    "amount_claimed": 1200})], "tool_use"),
                  response([text("Please confirm the claim in the app.")])],
         _check_gated("CLAIMS")),
    Case("admin_decision_requires_confirmation", ADMIN, "Reject claim 9, duplicate",
         lambda: [response([tool_use("decide_claim", {"claim_id": 9, "decision": "reject",
                                                      "notes": "Duplicate of claim 8"})], "tool_use"),
                  response([text("Queued for your confirmation.")])],
         _check_gated("CLAIMS")),
    Case("invalid_tool_input_is_error", CLIENT, "Show policy abc",
         lambda: [response([tool_use("get_policy", {"policy_id": "abc"})], "tool_use"),
                  response([text("That id looks wrong.")])],
         _check_invalid_input),
    Case("refusal_gets_safe_reply", CLIENT, "something the classifier declines",
         lambda: [response([], "refusal")], _check_refusal),
    Case("max_steps_cap", CLIENT, "loop forever",
         lambda: [response([tool_use("list_products", {})], "tool_use") for _ in range(5)],
         _check_max_steps, routes={"POLICY": {("GET", "/api/products"): []}}, max_steps=3),
    Case("downstream_error_surfaces", CLIENT, "Show policy 42",
         lambda: [response([tool_use("get_policy", {"policy_id": 42})], "tool_use"),
                  response([text("I couldn't find that policy.")])],
         _check_downstream_error),
    Case("context_layout_is_cache_friendly", CLIENT, "hello",
         lambda: [response([text("Hi!")])], _check_context_layout),
    Case("parallel_tool_results_in_one_message", CLIENT, "Policies and claims please",
         lambda: [response([tool_use("list_my_policies", {}), tool_use("list_my_claims", {})], "tool_use"),
                  response([text("Here you go.")])],
         _check_parallel_results,
         routes={"POLICY": {("GET", "/api/policies"): []}, "CLAIMS": {("GET", "/api/claims"): []}}),
]
