"""Live tool-choice evals against the real model (costs money; skipped without ANTHROPIC_API_KEY).

python -m agent_service.evals.run_live
Each golden checks that Claude picked the right first tool for a prompt. Services are faked.
"""
import os
import sys

from insurance_common.db import Database

from ..harness.loop import AgentHarness
from ..harness.tools import REGISTRY
from ..llm import AnthropicLLM
from ..models import AgentSession, Base
from .fakes import ADMIN, CLIENT, fake_services

PRODUCTS = [{"code": "HOME-PLUS", "name": "Home Plus", "line": "home", "base_rate": 350,
             "coverage_options": [200000, 400000], "deductible_options": [500, 1000], "active": True}]
ROUTES = {
    "POLICY": {("GET", "/api/policies"): [{"id": 1, "policy_number": "POL-1", "status": "active",
                                           "product_code": "HOME-PLUS", "premium": 980.0}],
               ("GET", "/api/products"): PRODUCTS},
    "CLAIMS": {("GET", "/api/claims"): [{"id": 4, "claim_number": "CLM-4", "status": "submitted",
                                         "fraud_score": 55, "amount_claimed": 9000}]},
    "PAYMENT": {("GET", "/api/billing/invoices"): []},
}

GOLDENS = [
    (CLIENT, "What policies do I have right now?", {"list_my_policies"}),
    (CLIENT, "How much would home insurance cost me?", {"list_products", "get_quote"}),
    (CLIENT, "Do I owe you any money?", {"list_my_invoices"}),
    (ADMIN, "Which claims are waiting in the queue?", {"list_claims", "claims_stats"}),
]


def main() -> int:
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
        print("SKIP live evals: no ANTHROPIC_API_KEY")
        return 0
    llm = AnthropicLLM()
    failed = 0
    for principal, prompt, expected in GOLDENS:
        database = Database("sqlite://")
        database.create_all(Base)
        with database.SessionLocal() as db, fake_services(ROUTES):
            session = AgentSession(user_id=principal.id, role=principal.role, title=prompt, messages=[],
                                   pending_notes=[])
            db.add(session)
            db.flush()
            result = AgentHarness(llm, REGISTRY).run(db, session, principal, prompt)
        first = result.tool_calls[0]["name"] if result.tool_calls else None
        ok = first in expected
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  [{principal.role}] {prompt!r} -> {first} (expected {sorted(expected)})")
    print(f"\n{len(GOLDENS) - failed}/{len(GOLDENS)} live goldens passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
