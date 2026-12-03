# 04 — Agent design

**Agent = model + harness.** Claude decides *what* to do; our harness (in `services/agent_service`) decides *whether it may*, executes it, and records it.

Code map (being implemented in `services/agent_service/agent_service/`):
`llm.py` (Anthropic client + mock/scripted LLMs) · `harness/loop.py` (agent loop) · `harness/tools.py` (registry) · `harness/guardrails.py` (validation, redaction, wrapping) · `context/prompts.py` + `context/knowledge/*.md` · `evals/run_offline.py`, `evals/run_live.py`.

## Two agents, one harness

| | Client **Assistant** | Admin **Copilot** |
|---|---|---|
| Users | policyholders | underwriters / adjusters |
| Goal | self-service, explain, quote, file claims | triage claims, explain fraud signals, portfolio insight, decide claims |
| Prompt | `CLIENT_SYSTEM` | `ADMIN_SYSTEM` |
| Tools | client set | admin set |
| Writes | file claim (confirm) | decide claim (confirm) |

Selected by the JWT role — the user can't switch agents.

## Tool catalog

| Tool | Role | Confirm | Calls |
|---|---|---|---|
| `list_products` | client, admin | – | GET /api/products |
| `get_quote` | client | – | POST /api/quotes (creates an *open* quote, no commitment) |
| `list_my_policies` | client | – | GET /api/policies |
| `get_policy` | client | – | GET /api/policies/{id} |
| `list_my_claims` | client | – | GET /api/claims |
| `get_claim_status` | client | – | GET /api/claims/{id} |
| `list_my_invoices` | client | – | GET /api/billing/invoices |
| `file_claim` | client | **yes** | POST /api/claims |
| `list_claims` | admin | – | GET /api/claims?status= |
| `get_claim` | admin | – | GET /api/claims/{id} (+ fraud flags, timeline) |
| `portfolio_stats` | admin | – | GET policies/claims/billing stats |
| `decide_claim` | admin | **yes** | POST /api/claims/{id}/decision |

Deliberately **not** tools: paying invoices (card data must never touch the LLM), accepting quotes (done by the user in the Quote page), managing users/products.

## Model configuration

| Setting | Value | Why |
|---|---|---|
| Model | `claude-opus-5-5` (env `AGENT_MODEL`) | current default Opus |
| Thinking | adaptive (always on for this model) | multi-step tool reasoning |
| Effort | `medium` (env `AGENT_EFFORT`) | chat + light tool use; raise to `high` for copilot if evals show headroom |
| `max_tokens` | 16,000, non-streaming | short answers; keeps under HTTP timeouts |
| Tool choice | `auto` | forced tool choice is not supported on this model |
| Refusals | server-side `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`) + check `stop_reason == "refusal"` before reading content | safety classifier false positives shouldn't strand a user |
| Caching | `cache_control` on the last system block | stable prefix per role |

## Why a manual loop (not the SDK tool runner)
We need per-call control the runner doesn't give cleanly in one place: role-scoped registry, pydantic validation with `is_error` results, **confirmation gate that returns a synthetic result instead of executing**, redaction/wrapping of results, per-call audit rows, step caps, refusal / `max_tokens` handling, and persisting exact content blocks for append-only history.

## Loop (per user message)
```
load session → append user turn
for step in 1..MAX_STEPS:
    resp = llm.create(system, tools(role), messages)
    append resp.content (unchanged)
    if refusal → reply "can't help with that", stop
    if stop_reason != tool_use → reply = text blocks, stop
    for each tool_use (parallel calls supported):
        tool = registry.get(name, role)    → unknown/forbidden → is_error
        inp  = tool.input_model(**input)   → ValidationError → is_error
        if tool.requires_confirmation → PendingAction(pending), result "awaiting user confirmation #id"
        else → handler(ctx with user token) → redact + wrap
        audit ToolCallLog
    append ONE user message with all tool_results
step cap hit → reply "I need to stop here…"
save AgentRun (tokens, latency, stop_reason)
```

## Confirmation flow
1. Model calls `file_claim` → harness stores `PendingAction` and tells the model it awaits confirmation; model tells the user.
2. UI shows an action card with a summary → **Confirm** / **Reject** (`POST /api/agent/actions/{id}/confirm|reject`).
3. Confirm executes the tool with the user's token; result is appended to the session as a note so the model knows the outcome next turn.

## Mock mode
`AGENT_MODE=mock` (or no Anthropic credentials) uses a deterministic keyword router LLM: maps intents like "policies/claims/products/invoices" to a tool call, then summarizes the result. Replies are labelled `mode: "mock"`. Used for demos without a key and in CI.

## Failure handling
| Failure | Behaviour |
|---|---|
| Downstream 4xx | tool_result `is_error` with detail → model explains / asks for correction |
| Downstream 5xx/timeout | `is_error` "service temporarily unavailable" |
| Anthropic 429/5xx | SDK retries (2); then 503 to UI "assistant busy" |
| Refusal | fallback model; if still refused, polite decline |
| `max_tokens` | return partial text with notice |
| Step cap | stop with a summary of what was done |
