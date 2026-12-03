# 05 — Service development

## Template (follow `services/auth_service`)
```
services/<svc>_service/
├── <svc>_service/main.py      # app = create_app(...), routes, db = Database(DATABASE_URL)
├── <svc>_service/models.py    # SQLAlchemy 2.0 typed models, own Base
├── <svc>_service/schemas.py   # pydantic v2 in/out models
├── <svc>_service/<logic>.py   # pure domain logic (rating.py, fraud.py, gateway.py) — unit-test heavy
├── tests/conftest.py          # DATABASE_URL=sqlite:// before import; TestClient fixture
├── tests/test_*.py
├── pytest.ini  requirements.txt  Dockerfile
```
Shared lib `services/common/insurance_common`:
- `create_app(name, lifespan=...)` — `/health`, CORS, request-id + access log.
- `Database(url)` — engine/session; `db.session` is the FastAPI dependency.
- `get_current_user`, `require_roles("admin")`, `ensure_owner_or_staff(user, owner_id)`, `create_token`, `service_token(name)`.
- `ServiceClient(base_url).get/post/patch(path, token, json=...)` — maps downstream 4xx through, 5xx → 502, network → 503.
- `human_id("CLM")`, `money(x)`, `utcnow()`.

## Rules
1. Contract first (`docs/02-architecture.md`), then code, then `contract-checker`.
2. Put domain rules in **pure functions** (no DB/HTTP) so they're trivially testable.
3. Delegated reads forward `user.token`; workflow writes use `service_token(...)`.
4. Never access another service's database.
5. Return 404 (not 403) for other users' records.
6. Never log request bodies on payment routes.

## Testing strategy

| Level | What | Tooling |
|---|---|---|
| Unit | rating engine, fraud score, Luhn, redaction, harness loop with scripted LLM | pytest |
| Service/API | each route incl. auth, ownership, status transitions; downstream mocked by monkeypatching the module's `ServiceClient` | `fastapi.testclient.TestClient`, in-memory SQLite (`StaticPool`) |
| Agent evals | offline: scripted/mock LLM, assert tool selection, gating, role isolation; live: real model on a small prompt set | `evals/run_offline.py`, `evals/run_live.py` |
| Contract | routes vs doc | `contract-checker` subagent |
| E2E (manual/canary) | login → quote → accept → pay → claim → approve | docker compose + browser |

Tokens in tests: `create_token(user_id, email, name, role)`.

## Run locally
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e services/common anthropic pytest ruff
.\scripts\dev.ps1                     # services on 8001-8006, frontend on 5173 (Vite proxies /api/*)
.\scripts\test-all.ps1                # everything
cd services\quote_service; ..\..\.venv\Scripts\python -m pytest -k rating
```
Or the full stack: `copy .env.example .env; docker compose up --build` → http://localhost:8080.
