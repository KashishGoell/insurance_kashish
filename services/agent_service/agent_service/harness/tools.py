"""Role-scoped tool registry. Each tool calls a downstream service with the *user's* token,
so the service's own authorization (ownership, admin-only) still applies to the agent.

Deliberately NOT a tool: paying an invoice. Card data must never flow through the model,
so payment only happens on the Billing page (payment-service directly).
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from insurance_common import config
from insurance_common.http import ServiceClient
from insurance_common.security import Principal

POLICY = ServiceClient(config.POLICY_URL)
QUOTE = ServiceClient(config.QUOTE_URL)
CLAIMS = ServiceClient(config.CLAIMS_URL)
PAYMENT = ServiceClient(config.PAYMENT_URL)


@dataclass(frozen=True)
class ToolContext:
    principal: Principal

    @property
    def token(self) -> str:
        return self.principal.token


# --- input models (extra="forbid" -> additionalProperties: false) ---

class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_In):
    pass


class PolicyId(_In):
    policy_id: int = Field(description="Numeric policy id (not the POL- number)")


class ClaimId(_In):
    claim_id: int = Field(description="Numeric claim id (not the CLM- number)")


class QuoteId(_In):
    quote_id: int = Field(description="Numeric quote id (not the QTE- number)")


class GetQuoteIn(_In):
    product_code: str = Field(description="Product code, e.g. AUTO-STD, HOME-PLUS, HEALTH-SILVER, LIFE-TERM20")
    coverage_amount: float = Field(gt=0, description="Coverage amount; must be one of the product's coverage_options")
    deductible: float = Field(ge=0, description="Deductible; must be one of the product's deductible_options")
    term_months: int = Field(12, ge=1, le=360)
    risk_inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="auto: driver_age, vehicle_year, accidents_last_5y | home: property_age, "
                    "location_risk (low|medium|high), has_alarm | health: age, smoker, "
                    "pre_existing_conditions | life: age, smoker",
    )


class FileClaimIn(_In):
    policy_id: int
    incident_date: date = Field(description="YYYY-MM-DD")
    claim_type: str = Field(min_length=2, max_length=50, description="e.g. collision, theft, water_damage, fire")
    description: str = Field(min_length=10, max_length=2000)
    amount_claimed: float = Field(gt=0)


class ListClaimsIn(_In):
    status: Literal["submitted", "under_review", "approved", "rejected", "paid"] | None = None


class DecideClaimIn(_In):
    claim_id: int
    decision: Literal["approve", "reject"]
    approved_amount: float | None = Field(None, ge=0, description="Required when approving")
    notes: str = Field(min_length=3, max_length=1000, description="Reasoning recorded on the claim")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    roles: frozenset[str]
    handler: Callable[[ToolContext, Any], Any]
    requires_confirmation: bool = False
    summarize: Callable[[Any], str] | None = None

    def to_api(self) -> dict:
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {"name": self.name, "description": self.description, "input_schema": schema}

    def summary(self, args: BaseModel) -> str:
        return self.summarize(args) if self.summarize else f"{self.name} {args.model_dump_json()}"


class ToolRegistry:
    def __init__(self, tools: list[Tool]):
        self._tools = {t.name: t for t in tools}

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def for_role(self, role: str) -> list[Tool]:
        return [t for t in self._tools.values() if role in t.roles]

    def api_tools(self, role: str) -> list[dict]:
        # Registration order is fixed -> byte-identical tool list -> cacheable prefix
        return [t.to_api() for t in self.for_role(role)]


CLIENT = frozenset({"client"})
ADMIN = frozenset({"admin"})
BOTH = CLIENT | ADMIN

REGISTRY = ToolRegistry([
    # ---- client ----
    Tool("list_products", "List the insurance products currently on sale, with coverage and deductible options.",
         NoArgs, BOTH, lambda ctx, a: POLICY.get("/api/products", ctx.token)),
    Tool("get_quote", "Price a new quote for the customer. Saves an open quote valid for 30 days; does not buy it.",
         GetQuoteIn, CLIENT, lambda ctx, a: QUOTE.post("/api/quotes", ctx.token, json=a.model_dump(mode="json"))),
    Tool("list_my_policies", "List the signed-in customer's policies with status, coverage and premium.",
         NoArgs, CLIENT, lambda ctx, a: POLICY.get("/api/policies", ctx.token)),
    Tool("get_policy", "Get one policy by numeric id.",
         PolicyId, BOTH, lambda ctx, a: POLICY.get(f"/api/policies/{a.policy_id}", ctx.token)),
    Tool("list_my_claims", "List the signed-in customer's claims and their status.",
         NoArgs, CLIENT, lambda ctx, a: CLAIMS.get("/api/claims", ctx.token)),
    Tool("get_claim", "Get one claim by numeric id, including its status timeline and fraud signals.",
         ClaimId, BOTH, lambda ctx, a: CLAIMS.get(f"/api/claims/{a.claim_id}", ctx.token)),
    Tool("list_my_invoices", "List the signed-in customer's invoices (open, paid, void).",
         NoArgs, CLIENT, lambda ctx, a: PAYMENT.get("/api/billing/invoices", ctx.token)),
    Tool("file_claim", "File a new claim on an active policy. Queued for the customer's confirmation in the app.",
         FileClaimIn, CLIENT, lambda ctx, a: CLAIMS.post("/api/claims", ctx.token, json=a.model_dump(mode="json")),
         requires_confirmation=True,
         summarize=lambda a: f"File a {a.claim_type} claim for {a.amount_claimed:.2f} on policy #{a.policy_id} "
                             f"(incident {a.incident_date.isoformat()})"),
    Tool("accept_quote", "Accept an open quote: creates the policy and its first invoice. Queued for confirmation.",
         QuoteId, CLIENT, lambda ctx, a: QUOTE.post(f"/api/quotes/{a.quote_id}/accept", ctx.token),
         requires_confirmation=True, summarize=lambda a: f"Accept quote #{a.quote_id} and create the policy"),
    # ---- admin ----
    Tool("list_claims", "List all claims, optionally filtered by status.",
         ListClaimsIn, ADMIN,
         lambda ctx, a: CLAIMS.get("/api/claims", ctx.token, params={"status": a.status} if a.status else None)),
    Tool("claims_stats", "Claims KPIs: totals by status, amounts claimed/approved, flagged count.",
         NoArgs, ADMIN, lambda ctx, a: CLAIMS.get("/api/claims/stats", ctx.token)),
    Tool("policy_stats", "Policy portfolio KPIs: totals by status and line, active premium.",
         NoArgs, ADMIN, lambda ctx, a: POLICY.get("/api/policies/stats", ctx.token)),
    Tool("billing_stats", "Billing KPIs: premium collected, outstanding, payouts.",
         NoArgs, ADMIN, lambda ctx, a: PAYMENT.get("/api/billing/stats", ctx.token)),
    Tool("review_claim", "Move a submitted claim to under_review. Queued for the administrator's confirmation.",
         ClaimId, ADMIN, lambda ctx, a: CLAIMS.post(f"/api/claims/{a.claim_id}/review", ctx.token),
         requires_confirmation=True, summarize=lambda a: f"Start review of claim #{a.claim_id}"),
    Tool("decide_claim", "Approve (with amount) or reject a claim. Queued for the administrator's confirmation.",
         DecideClaimIn, ADMIN,
         lambda ctx, a: CLAIMS.post(f"/api/claims/{a.claim_id}/decision", ctx.token,
                                    json=a.model_dump(mode="json", exclude_none=True)),
         requires_confirmation=True,
         summarize=lambda a: (f"Approve claim #{a.claim_id} for {a.approved_amount or 0:.2f}"
                              if a.decision == "approve" else f"Reject claim #{a.claim_id}") + f" — {a.notes}"),
])
