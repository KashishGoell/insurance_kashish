---
name: new-microservice
description: Scaffold a new FastAPI microservice in this repo following the auth_service pattern, contract-first, and register it in compose, gateway, k8s and CI. Use when adding a service or splitting one.
---

# New microservice

Work **contract-first**. Do not write code until step 1 is in the doc.

## 1. Contract
1. Add a row to the service table in `docs/02-architecture.md` (name, package, next free dev port 800N, owned data, route prefix).
2. Add an "API contracts" subsection: method, path, who (P/C/A/S), body → response, status enums.
3. Add any new service→service edge to the mermaid diagram (it drives the k8s NetworkPolicy).

## 2. Scaffold (copy `services/auth_service`)
```
services/<name>_service/
├── <name>_service/__init__.py
├── <name>_service/models.py     # own DeclarativeBase; utcnow defaults
├── <name>_service/schemas.py    # pydantic in/out, ConfigDict(from_attributes=True)
├── <name>_service/main.py       # db = Database(os.getenv("DATABASE_URL", "sqlite:///./<name>.db"))
│                                # app = create_app("<name>-service", lifespan=...)
├── tests/conftest.py            # os.environ["DATABASE_URL"]="sqlite://" BEFORE importing app
├── tests/test_<name>.py
├── pytest.ini                   # [pytest] pythonpath = . / testpaths = tests
├── requirements.txt             # service-only extras; base deps come from services/common
└── Dockerfile                   # context ./services, non-root uid 10001, /data volume, HEALTHCHECK
```
Rules:
- Auth via `get_current_user` / `require_roles(...)`; ownership via `ensure_owner_or_staff`.
- Cross-service calls only through `ServiceClient(config.X_URL)`; forward `user.token` for delegated reads, `service_token("<name>")` for workflow writes. Add `X_URL` to `insurance_common/config.py` if new.
- Use `human_id("PFX")` and `money()`.
- Tests: mock downstream with `monkeypatch.setattr(main.policy_client, "get", fake)`; mint tokens with `create_token`.

## 3. Register everywhere (checklist)
- [ ] `docker-compose.yml` service + named volume + env URLs
- [ ] `gateway/nginx.conf` `location /api/<prefix>`
- [ ] `frontend/vite.config.ts` dev proxy
- [ ] `deploy/k8s/services.yaml` (Deployment, Service, PDB) + configmap URL + NetworkPolicy edges
- [ ] `.github/workflows/ci.yml` test matrix, docker matrix, Snyk manifest list
- [ ] `scripts/dev.ps1` and `scripts/test-all.ps1` service lists
- [ ] `CLAUDE.md` service table
- [ ] If the agent should use it: follow the `agent-tool` skill

## 4. Verify
```powershell
cd services/<name>_service; ..\..\.venv\Scripts\python -m pytest
..\..\.venv\Scripts\ruff check .
docker compose config -q
```
Then run the `contract-checker` subagent.
