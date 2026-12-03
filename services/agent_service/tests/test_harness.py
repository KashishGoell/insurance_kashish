import pytest

from agent_service.evals.cases import CASES, run_case
from agent_service.harness.tools import REGISTRY


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_harness_scenario(case):
    assert run_case(case) == []


def test_tool_schemas_forbid_extra_properties():
    for role in ("client", "admin"):
        for tool in REGISTRY.api_tools(role):
            assert tool["input_schema"]["type"] == "object"
            assert tool["input_schema"].get("additionalProperties") is False, tool["name"]


def test_role_tool_sets():
    client = {t.name for t in REGISTRY.for_role("client")}
    admin = {t.name for t in REGISTRY.for_role("admin")}
    assert {"file_claim", "accept_quote", "list_my_policies"} <= client
    assert not client & {"decide_claim", "review_claim", "list_claims", "claims_stats"}
    assert {"decide_claim", "review_claim", "list_claims"} <= admin
    assert "pay_invoice" not in client | admin  # card data never flows through the model
    gated = {t.name for t in REGISTRY.for_role("client") + REGISTRY.for_role("admin") if t.requires_confirmation}
    assert gated == {"file_claim", "accept_quote", "review_claim", "decide_claim"}
