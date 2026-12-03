# 02 — Architecture

> Source of truth for service boundaries and API contracts. Change this file **before** changing a contract in code.

## System view

```mermaid
flowchart LR
  subgraph Browser
    C[Client portal]
    A[Admin portal]
  end
  C & A --> GW[API Gateway<br/>nginx :8080]
  GW --> AUTH[auth-service]
  GW --> POL[policy-service]
  GW --> QUO[quote-service]
  GW --> CLM[claims-service]
  GW --> PAY[payment-service]
  GW --> AGT[agent-service<br/>Claude + harness]
  QUO -->|create policy| POL
  QUO -->|create invoice| PAY
  PAY -->|activate policy| POL
  CLM -->|verify policy| POL
  CLM -->|create payout| PAY
  AGT -->|tools, user JWT| POL & QUO & CLM & PAY
  AGT -->|Messages API| CLAUDE[(Claude API)]
```

| # | Service | Package | Dev port | Owns (DB-per-service) | Route prefix(es) |
|---|---------|---------|----------|------------------------|------------------|
| 1 | auth-service | `services/auth_service` | 8001 | users | `/api/auth` |
| 2 | policy-service | `services/policy_service` | 8002 | products, policies | `/api/products`, `/api/policies` |
| 3 | quote-service | `services/quote_service` | 8003 | quotes, rating engine | `/api/quotes` |
| 4 | claims-service | `services/claims_service` | 8004 | claims, claim events | `/api/claims` |
| 5 | payment-service | `services/payment_service` | 8005 | invoices, payments, payouts | `/api/billing` |
| 6 | agent-service | `services/agent_service` | 8006 | agent sessions, runs, tool-call audit, pending actions | `/api/agent` |

In containers every service listens on **8000**; the gateway proxies by path prefix, so a route path is identical whether you hit the service directly or via the gateway.

## Cross-cutting conventions (`services/common/insurance_common`)

- **Auth**: HS256 JWT signed with `JWT_SECRET`. Claims: `sub` (user id, str), `email`, `name`, `role` ∈ `client | admin | service`, `exp`. `Authorization: Bearer <token>` on every non-public route.
- **User-delegated calls**: when acting on behalf of a user (agent tools, claims→policy lookup) the caller forwards the user's bearer token.
- **System calls**: when one service mutates another as part of a workflow (quote→policy create, payment→policy activate, claims→payout) it uses a short-lived `role=service` token from `service_token()`.
- **Errors**: JSON `{"detail": "..."}` with proper HTTP status. Downstream failures surface as `502` with the downstream detail.
- **IDs**: integer PKs; human-readable numbers `POL-xxxxxx`, `QTE-xxxxxx`, `CLM-xxxxxx`, `INV-xxxxxx`, `PAY-xxxxxx`, `PO-xxxxxx`.
- **Money**: floats rounded to 2dp in API (production: integer cents / Decimal — see 08-production).
- **Every service**: `GET /health` → `{"status":"ok","service":"<name>"}`.
- **Config env**: `DATABASE_URL` (default `sqlite:///./<service>.db`), `JWT_SECRET`, `AUTH_URL`, `POLICY_URL`, `QUOTE_URL`, `CLAIMS_URL`, `PAYMENT_URL` (defaults `http://localhost:800N`).

## API contracts

Legend — **P** public, **C** client (own records only), **A** admin, **S** service token.

### auth-service
| Method | Path | Who | Body → Response |
|---|---|---|---|
| POST | `/api/auth/register` | P | `{email,name,password}` → `{access_token, token_type, user}` (role=client) |
| POST | `/api/auth/login` | P | `{email,password}` → `{access_token, token_type, user}` |
| GET | `/api/auth/me` | C/A | → `user` |
| GET | `/api/auth/users` | A | → `[user]` |

`user = {id, email, name, role, created_at}`. Admin seeded from `ADMIN_EMAIL`/`ADMIN_PASSWORD` (dev defaults `admin@insure.local` / `Admin123!`). Passwords: PBKDF2-SHA256, 600k iterations.

### policy-service
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/api/products` | P | active products; `?include_inactive=true` for A |
| GET | `/api/products/{code}` | P | |
| POST | `/api/products` | A | `{code,name,line,description,base_rate,coverage_options:[float],deductible_options:[float]}` |
| PATCH | `/api/products/{code}` | A | partial update incl. `active` |
| POST | `/api/policies` | S/A | `{customer_id,customer_email,product_code,coverage_amount,deductible,premium,term_months,risk_data}` → policy (status `pending_payment`) |
| GET | `/api/policies` | C/A/S | C sees own; A/S may filter `?customer_id=&status=` |
| GET | `/api/policies/stats` | A | `{total, by_status:{}, by_line:{}, active_premium}` |
| GET | `/api/policies/{id}` | C(own)/A/S | |
| POST | `/api/policies/{id}/activate` | S/A | `pending_payment → active` |
| POST | `/api/policies/{id}/cancel` | C(own)/A | → `cancelled` |

`product = {id,code,name,line,description,base_rate,coverage_options,deductible_options,active}`; `line ∈ auto|home|health|life`; `base_rate` = annual premium per 100k coverage.
`policy = {id,policy_number,customer_id,customer_email,product_code,line,coverage_amount,deductible,premium,term_months,start_date,end_date,status,risk_data,created_at}`; status ∈ `pending_payment|active|cancelled|expired`.

Seed products: `AUTO-STD` (auto, 1800), `HOME-PLUS` (home, 350), `HEALTH-SILVER` (health, 2400), `LIFE-TERM20` (life, 220).

### quote-service
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/api/quotes` | C | `{product_code, coverage_amount, deductible, term_months=12, risk_inputs:{}}` → quote |
| GET | `/api/quotes` | C/A | |
| GET | `/api/quotes/{id}` | C(own)/A | |
| POST | `/api/quotes/{id}/accept` | C(own) | creates policy (S) + first invoice (S) → `{quote, policy, invoice}` |

`quote = {id,quote_number,customer_id,customer_email,product_code,line,coverage_amount,deductible,term_months,risk_inputs,eligible,decline_reasons:[str],premium,breakdown:{},status,expires_at,policy_id,created_at}`; status ∈ `open|accepted|declined|expired`. Quotes expire after 30 days.

Rating engine (`quote_service/rating.py`, pure):
`premium = base_rate × (coverage/100000) × risk_factor × deductible_factor × (term_months/12)`, rounded 2dp.
- deductible_factor: `0→1.10, ≤500→1.00, ≤1000→0.92, ≤2500→0.85, else 0.80`
- auto `{driver_age, vehicle_year, accidents_last_5y}`: age<25 ×1.6, age>70 ×1.3; vehicle age>10y ×1.15; ×(1+0.25·accidents); decline if accidents≥4 or age<18
- home `{property_age, location_risk: low|medium|high, has_alarm}`: age>40 ×1.25; medium ×1.2, high ×1.6; alarm ×0.9
- health `{age, smoker, pre_existing_conditions}`: age bands <30 ×0.8, <45 ×1.0, <60 ×1.4, else ×2.0; smoker ×1.5; ×(1+0.15·conditions); decline if age>80
- life `{age, smoker}`: ×(1 + max(0, age-30)·0.06); smoker ×2.0; decline if age>75 or age<18

### claims-service
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/api/claims` | C | `{policy_id, incident_date, claim_type, description, amount_claimed}`; verifies policy (forwarded user token): own, `active`, incident within term, amount ≤ coverage |
| GET | `/api/claims` | C/A | A filter `?status=` |
| GET | `/api/claims/stats` | A | `{total, by_status:{}, total_claimed, total_approved, flagged}` |
| GET | `/api/claims/{id}` | C(own)/A | includes `events:[{status,note,actor,created_at}]` |
| POST | `/api/claims/{id}/review` | A | `submitted → under_review` |
| POST | `/api/claims/{id}/decision` | A | `{decision: approve|reject, approved_amount?, notes}`; approve → payout via payment-service (S) → `paid` |

`claim = {id,claim_number,policy_id,policy_number,customer_id,customer_email,incident_date,claim_type,description,amount_claimed,approved_amount,status,fraud_score,fraud_flags:[str],decision_notes,decided_by,created_at,updated_at}`; status ∈ `submitted|under_review|approved|rejected|paid`.

Fraud rules (score 0–100, flagged ≥ 50): amount > 80% coverage (+30); incident within 30 days of policy start (+25); ≥2 prior claims on policy (+20); filed > 180 days after incident (+15); description < 30 chars (+10).
Approve guard: `approved_amount ≤ min(amount_claimed, coverage_amount − deductible)`.

### payment-service
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/api/billing/invoices` | S/A | `{policy_id,policy_number,customer_id,amount,due_days=14}` |
| GET | `/api/billing/invoices` | C/A | |
| POST | `/api/billing/invoices/{id}/pay` | C(own) | `{card_number, expiry, cvc}` → Luhn check; card ending `0002` declines (402); stores only last4; success → activate policy (S) |
| POST | `/api/billing/payouts` | S/A | `{claim_id, claim_number, customer_id, amount}` |
| GET | `/api/billing/payouts` | C/A | |
| GET | `/api/billing/stats` | A | `{premium_collected, outstanding, payouts_total, invoices_by_status:{}}` |

### agent-service
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/api/agent/chat` | C/A | `{message, session_id?}` → `{session_id, reply, tool_calls:[{name,input,is_error}], pending_actions:[action], stop_reason, mode}` |
| GET | `/api/agent/sessions` | C/A | own sessions |
| GET | `/api/agent/sessions/{id}` | owner | `{id,title,transcript:[{role,text}]}` |
| POST | `/api/agent/actions/{id}/confirm` | owner | executes the gated tool with the user's token → `action` |
| POST | `/api/agent/actions/{id}/reject` | owner | → `action` |
| GET | `/api/agent/runs` | A | audit: runs + tool calls |

`action = {id, session_id, tool_name, input, summary, status: pending|executed|rejected|failed, result}`.

## Key workflows

```mermaid
sequenceDiagram
  participant U as Client
  participant Q as quote
  participant P as policy
  participant B as payment
  U->>Q: POST /api/quotes
  Q->>P: GET /api/products/{code}
  Q-->>U: quote (premium, breakdown)
  U->>Q: POST /api/quotes/{id}/accept
  Q->>P: POST /api/policies (service) → pending_payment
  Q->>B: POST /api/billing/invoices (service)
  U->>B: POST /api/billing/invoices/{id}/pay
  B->>P: POST /api/policies/{id}/activate (service) → active
```

```mermaid
sequenceDiagram
  participant U as Client
  participant C as claims
  participant P as policy
  participant A as Admin
  participant B as payment
  U->>C: POST /api/claims
  C->>P: GET /api/policies/{id} (user token)
  C-->>U: claim (fraud_score)
  A->>C: POST /review, POST /decision approve
  C->>B: POST /api/billing/payouts (service) → claim paid
```

## Repository layout

```
insurance/
├── CLAUDE.md                  # Claude Code project memory
├── .claude/                   # Claude Code harness: settings, hooks, skills, subagents
├── docs/                      # 01..08 — one doc per lifecycle phase
├── services/
│   ├── common/                # insurance_common shared lib (auth, db, http, app factory)
│   ├── auth_service/ policy_service/ quote_service/
│   ├── claims_service/ payment_service/ agent_service/
├── frontend/                  # React + Vite + TS (client + admin portals)
├── gateway/                   # nginx config
├── deploy/k8s/                # production manifests
├── .github/workflows/         # CI + Snyk security
└── docker-compose.yml
```
