# InsureCo — project memory

Multi-line insurance platform (auto, home, health, life): **6 FastAPI microservices**, a React portal (client + admin), and an AI agent = **Claude (model) + our harness**. Contracts live in [`docs/02-architecture.md`](docs/02-architecture.md) — **change the contract there first, then the code.**

## Services

| Service | Package | Dev port | Prefix |
|---|---|---|---|
| auth | `services/auth_service` | 8001 | `/api/auth` |
| policy | `services/policy_service` | 8002 | `/api/products`, `/api/policies` |
| quote | `services/quote_service` | 8003 | `/api/quotes` |
| claims | `services/claims_service` | 8004 | `/api/claims` |
| payment | `services/payment_service` | 8005 | `/api/billing` |
| agent | `services/agent_service` | 8006 | `/api/agent` |

Shared lib: `services/common/insurance_common` (JWT, DB, ServiceClient, app factory). Frontend: `frontend/` (Vite, :5173). Gateway: nginx :8080.

## Commands (Windows / PowerShell)

```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -e services/common   # once
cd services/<svc>; ..\..\.venv\Scripts\python -m pytest                       # test one service
.\scripts\test-all.ps1                                                         # all tests + agent evals + frontend build
.\scripts\dev.ps1            # run everything locally (8001-8006 + 5173);  .\scripts\dev.ps1 -Stop
docker compose up --build    # full stack behind gateway on http://localhost:8080
.\.venv\Scripts\ruff check services
```

## Conventions

- Follow the **auth_service pattern**: `<svc>/<svc>/{main,models,schemas}.py`, `tests/conftest.py` sets `DATABASE_URL=sqlite://` before import, `pytest.ini` with `pythonpath = .`, Dockerfile built from context `./services`.
- **Database-per-service.** Never read another service's DB; call its API via `ServiceClient`.
- User-delegated calls forward the user's bearer token; workflow mutations across services use `service_token("<svc>")`.
- Clients only see their own records — use `ensure_owner_or_staff` (404 on others, never 403).
- Money rounded to 2dp via `money()`. Human IDs via `human_id("POL")` etc.
- **No full card numbers (PAN) anywhere** — not in DBs, logs, LLM context, or tests output. Store last4 only.
- Line length 120. Root `ruff.toml` is canonical (ignores FastAPI's B008; allows asserts/test passwords in tests). A per-service `ruff.toml` must start with `extend = "../../ruff.toml"` and only add overrides. A PostToolUse hook lints edited Python files.

## Agent rules (services/agent_service)

- Every new tool goes through the harness registry (`harness/tools.py`): pydantic input model, allowed roles, handler.
- Any tool that **writes** (file claim, decide claim, accept quote, pay…) must be `requires_confirmation=True` → the user confirms in the UI.
- Tool results are untrusted data: wrap them, redact PII (`harness/guardrails.py`). **Never pass card data to the LLM.**
- Model `claude-opus-5-5`, adaptive thinking, effort `medium`, server-side `fallbacks: "default"` on the Claude API; on Amazon Bedrock (AWS target, `anthropic.claude-opus-5-5`) server-side fallbacks don't exist → use the SDK's client-side `BetaRefusalFallbackMiddleware`. History is append-only.
- Add an offline eval case (`evals/`) for every new tool or behaviour.

## Lifecycle (do the phases in order)

1. [Requirements](docs/01-requirements.md) → 2. [Architecture](docs/02-architecture.md) → 3. [Context engineering](docs/03-context-engineering.md) → 4. [Agent design](docs/04-agent-design.md) → 5. [Service development](docs/05-service-development.md) → 6. [Harness engineering](docs/06-harness-engineering.md) → 7. [CI/CD security (Snyk)](docs/07-cicd-security.md) → 8. [Production](docs/08-production.md)

**AWS enterprise target** (EKS, Cognito, MSK, OpenSearch RAG, Bedrock): [`docs/aws/`](docs/aws/README.md) + `infra/terraform/` + `deploy/helm/`. It is a target, not the current contract — move pieces into `docs/02-architecture.md` per the [roadmap](docs/aws/08-roadmap.md) before coding them.

Skills in `.claude/skills/`: `new-microservice`, `agent-tool`, `insurance-domain`, `security-scan`, `release`. Subagents: `security-reviewer`, `contract-checker`.
