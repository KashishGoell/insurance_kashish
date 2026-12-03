# InsureCo — AI-assisted insurance platform

Multi-line insurance (auto · home · health · life) built as **6 FastAPI microservices**, a **React** portal with **client** and **admin** areas, and an AI **agent = Claude (model) + our harness** that acts on the signed-in user's behalf.

```
Browser ─▶ nginx gateway :8080 ─┬─ auth-service      /api/auth
                                ├─ policy-service    /api/products, /api/policies
                                ├─ quote-service     /api/quotes      (rating engine)
                                ├─ claims-service    /api/claims      (fraud scoring)
                                ├─ payment-service   /api/billing     (mock card gateway)
                                └─ agent-service     /api/agent       (Claude + harness)
```

## Quickstart — Docker
```powershell
copy .env.example .env        # set JWT_SECRET; optionally ANTHROPIC_API_KEY
docker compose up --build
```
Open http://localhost:8080. Without an API key the agent runs in **mock mode**.

## Quickstart — local dev (Windows)
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e services/common anthropic pytest ruff
.\scripts\dev.ps1             # services on 8001-8006, frontend on http://localhost:5173
.\scripts\test-all.ps1        # lint + all tests + agent evals + frontend build
.\scripts\dev.ps1 -Stop
```
Set `$env:ANTHROPIC_API_KEY` before `dev.ps1` to use the real model (`claude-opus-5-5`).

## Demo data
| What | Value |
|---|---|
| Admin | `admin@insure.local` / `Admin123!` |
| Client | register any email in the portal |
| Card (success) | `4242 4242 4242 4242`, any future expiry, any CVC |
| Card (declined) | `4000 0000 0000 0002` |
| Products | AUTO-STD, HOME-PLUS, HEALTH-SILVER, LIFE-TERM20 |

Happy path: register → Get quote → Accept → Billing → Pay → Policy active → File claim → (admin) review → approve → payout.

## Docs — the build lifecycle
1. [Requirements](docs/01-requirements.md)
2. [Architecture & API contracts](docs/02-architecture.md)
3. [Context engineering](docs/03-context-engineering.md)
4. [Agent design](docs/04-agent-design.md)
5. [Service development](docs/05-service-development.md)
6. [Harness engineering](docs/06-harness-engineering.md)
7. [CI/CD & security (Snyk)](docs/07-cicd-security.md)
8. [Production](docs/08-production.md)

**AWS enterprise target architecture** (EKS · Cognito · MSK · OpenSearch RAG · Bedrock · Terraform · Helm): [docs/aws/](docs/aws/README.md)

## Working with Claude Code
`CLAUDE.md` holds project memory. `.claude/` contains permissions + hooks (secret-file protection, ruff on every edit), skills (`new-microservice`, `agent-tool`, `insurance-domain`, `security-scan`, `release`) and subagents (`security-reviewer`, `contract-checker`).

## CI/CD
`.github/workflows/ci.yml`: ruff → tests (6 services) → agent evals → frontend build → Snyk (open source, code, IaC, containers; needs `SNYK_TOKEN`) → images to GHCR on `main`. `deploy.yml`: tag `v*` → production approval → `kubectl apply -k deploy/k8s`.
