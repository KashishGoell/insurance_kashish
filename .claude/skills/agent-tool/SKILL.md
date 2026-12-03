---
name: agent-tool
description: Add or change a tool in the agent_service harness (Claude + our loop). Covers the pydantic input model, role scoping, confirmation gating for writes, redaction, tests and an offline eval case. Use whenever the AI assistant/copilot needs a new capability.
---

# Add an agent tool

The agent is **model + harness**. The model only *proposes* tool calls; the harness in `services/agent_service/agent_service/harness/` validates, authorizes, gates, executes, redacts and audits them.

## 1. Decide the shape
| Question | Consequence |
|---|---|
| Who may use it? | `roles={"client"}`, `{"admin"}` or both. The tool is not even *shown* to other roles. |
| Does it change state (create/update/pay/decide)? | `requires_confirmation=True` — the harness records a `PendingAction`, returns "awaiting confirmation" to the model, and only executes after the user clicks Confirm. |
| Does the output contain PII / payment data? | Return only fields the model needs; guardrails redact emails/phones/card-like numbers anyway. **Never** return or accept card numbers. |

## 2. Implement (client or admin tool module)
```python
class GetClaimStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: int = Field(description="Numeric claim id from list_my_claims")

def get_claim_status(ctx: ToolContext, inp: GetClaimStatusInput) -> dict:
    claim = claims_client.get(f"/api/claims/{inp.claim_id}", ctx.token)   # user's token → service enforces ownership
    return {k: claim[k] for k in ("claim_number", "status", "amount_claimed", "approved_amount")}

registry.register(Tool(
    name="get_claim_status",
    description="Get the current status of ONE of the user's claims. Use after list_my_claims.",
    input_model=GetClaimStatusInput,
    handler=get_claim_status,
    roles={"client"},
    requires_confirmation=False,
))
```
Description tips: say *when* to use it, what it returns, and prerequisites. Keep tool registration order stable (prompt caching keys on the tools prefix).

## 3. Tests + evals
- Unit test in `services/agent_service/tests/` using the scripted fake LLM: the model emits `tool_use` → assert the handler ran (or a PendingAction was created for gated tools), role filtering, invalid input → `is_error` tool_result.
- Add an offline eval case under `evals/` (prompt, expected tool, forbidden tools) and run `python -m agent_service.evals.run_offline`.
- Optionally `run_live.py` with `ANTHROPIC_API_KEY` to check the real model picks the tool.

## 4. Docs
Update the tool catalog table in `docs/04-agent-design.md`.
