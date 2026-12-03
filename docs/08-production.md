# 08 — Production

## Topology (Kubernetes, `deploy/k8s/`)
- Namespace `insurance`; one Deployment + Service per microservice, gateway (nginx) + frontend, Ingress with TLS.
- 2 replicas min; HPA on `agent-service` (2–10) and `quote-service` (2–6) at 70% CPU; PDB `minAvailable: 1`.
- Pods: non-root (uid 10001), `readOnlyRootFilesystem`, drop ALL caps, `/tmp` emptyDir, resource requests/limits, readiness/liveness on `/health`.
- NetworkPolicy: default-deny; gateway → all services; documented edges only (quote→policy,payment · payment→policy · claims→policy,payment · agent→policy,quote,claims,payment); agent egress 443 for the Claude API; DNS allowed.

## Data
Dev uses SQLite per service. **Production: one Postgres database (and role) per service**:
1. Set `DATABASE_URL=postgresql+psycopg://…` from the secret; add `psycopg[binary]` to the service requirements.
2. Introduce **Alembic** per service (`alembic init`, autogenerate from models, replace `create_all` with `alembic upgrade head` run as a pre-deploy Job/initContainer).
3. Migrations are expand → migrate → contract so one-release rollback never needs a DB rollback.
4. Money: move to `Numeric(12,2)` / integer cents.
Managed Postgres (RDS/Cloud SQL/Azure DB) with PITR, daily snapshots retained 35 days, quarterly restore drill.

## Secrets & config
- ConfigMap `insurance-config`: service URLs, `AGENT_MODEL`, `AGENT_EFFORT`, CORS origins.
- Secret `insurance-secrets` (`JWT_SECRET`, `ANTHROPIC_API_KEY`, DB URLs) synced by External Secrets Operator from Vault / AWS Secrets Manager / Azure Key Vault. Rotate `JWT_SECRET` with dual-key validation window (backlog: move to RS256 + JWKS from auth-service).
- Payments: replace the mock gateway with a tokenizing PSP (card fields hosted by PSP) to stay out of PCI scope.

## Observability
- Logs: JSON to stdout with `rid` (request id) propagated via `x-request-id`; ship with Fluent Bit → Loki/ELK. No PII/PAN.
- Metrics: add `prometheus-fastapi-instrumentator`; RED metrics per route; agent metrics: runs, steps, tokens, cache read ratio, refusals, tool errors, pending-action confirm rate.
- Tracing: OpenTelemetry auto-instrumentation (FastAPI + httpx) → Tempo/Jaeger.
- Alerts: 5xx rate > 2% (5 min), p95 latency > SLO, agent refusal spike, payment failures spike, pod restarts.

## Scaling & cost
- Stateless services scale horizontally; DB connection pool per pod sized to DB limits (PgBouncer if needed).
- Agent cost levers: prompt caching (stable prefix), effort `medium`, step cap, per-user rate limit at the gateway (`limit_req` on `/api/agent`).

## Runbook
| Symptom | Check | Action |
|---|---|---|
| 502 from a service | `kubectl logs deploy/<svc>`; downstream health | rollback last deploy; scale |
| Quotes accepted but no policy | quote logs for policy-service 5xx | retry accept (idempotent backlog: outbox pattern) |
| Payments OK, policy still pending | payment logs for activate call | admin `POST /api/policies/{id}/activate` |
| Agent "busy" | Anthropic status, 429s in logs | raise rate tier, lower effort, enable mock fallback |
| Agent misbehaving | `/api/agent/runs` audit, tool errors | disable tool via config, add eval, hotfix prompt |

## Go-live checklist
- [ ] Strong `JWT_SECRET`, admin password rotated, seeded dev admin disabled
- [ ] Postgres per service + Alembic migrations + backups verified by restore
- [ ] Real PSP integrated; PCI SAQ-A confirmed
- [ ] TLS on ingress, HSTS, CORS restricted to the portal domain
- [ ] Snyk: zero open high/critical; SBOM archived
- [ ] Dashboards + alerts + on-call rota
- [ ] Load test (k6) at 2× expected peak
- [ ] Agent live evals passed; confirmation gate verified manually; prompt-injection tests passed
- [ ] DPIA / privacy notice covers AI assistant usage; data retention configured
- [ ] Rollback rehearsed
