# 01 — Requirements

## Goal
A digital insurer platform for four lines (auto, home, health, life) where **clients** self-serve quotes, policies, payments and claims, **admins** (underwriters/adjusters) run the book, and an **AI agent** (Claude + our harness) assists both.

## Personas

| Persona | Needs | Channel |
|---|---|---|
| **Client** (policyholder) | Get a price fast, buy cover, pay, file and track claims, ask questions in plain language | Client portal + Assistant |
| **Admin** (underwriter / claims adjuster / ops) | Review & decide claims, spot fraud, manage products, see portfolio KPIs, audit the AI | Admin portal + Copilot |
| **Agent** (Claude via harness) | Act *on behalf of* the signed-in user, only with that user's permissions, with confirmation for anything that changes state | `/api/agent` |

## Functional requirements

### Auth (AUTH)
- AUTH-1 Register as client with email, name, password (≥ 8 chars). Unique email.
- AUTH-2 Login returns a JWT (role client/admin), 120 min default expiry.
- AUTH-3 `me` endpoint; admin can list users.
- AUTH-4 Admin account is provisioned (seeded from env), never via public registration.

### Products & policies (POL)
- POL-1 Public product catalog (active only); admin creates/edits/deactivates products.
- POL-2 Policies are created only from an accepted quote (system call) or by admin.
- POL-3 Policy starts `pending_payment`; becomes `active` when its first invoice is paid.
- POL-4 Client sees only own policies; can cancel own policy. Admin sees all + stats.

### Quotes (QTE)
- QTE-1 Client requests a quote for product + coverage + deductible + term + line-specific risk inputs.
- QTE-2 Rating engine returns premium and a factor breakdown; underwriting rules may decline with reasons.
- QTE-3 Quote valid 30 days; accepting creates policy + first invoice atomically from the user's view.

### Claims (CLM)
- CLM-1 Client files a claim on an own **active** policy; incident date within policy term; amount ≤ coverage.
- CLM-2 System computes a fraud score and flags (≥ 50 flagged) — advisory only.
- CLM-3 Admin moves claim to review, approves (amount capped at `min(claimed, coverage − deductible)`) or rejects with notes.
- CLM-4 Approval triggers a payout; claim timeline (events) visible to the owner and admin.

### Billing (PAY)
- PAY-1 Invoices issued by the system; client pays own invoice by card.
- PAY-2 Card validated (Luhn); only last4 retained; declines return 402.
- PAY-3 Payment activates the policy; payouts recorded for approved claims.
- PAY-4 Admin sees collected premium, outstanding, payouts.

### Agent (AGT)
- AGT-1 Client assistant: explain products, produce quotes, list policies/claims/invoices, file a claim (with confirmation).
- AGT-2 Admin copilot: claims queue triage, claim details incl. fraud signals, portfolio stats, decide claim (with confirmation).
- AGT-3 The agent can only do what the signed-in user can do (user's token is forwarded).
- AGT-4 Every state-changing action requires an explicit user confirmation in the UI.
- AGT-5 Every run and tool call is audited and viewable by admins.
- AGT-6 Works without an API key in **mock mode** (demo/CI).

## Non-functional requirements

| Area | Requirement |
|---|---|
| Security | JWT on all non-public routes; ownership checks return 404; secrets from env/secret manager; least-privilege service tokens (5 min); Snyk gates in CI |
| Privacy (GDPR) | Data minimization; PII redacted from LLM tool results and logs; user data exportable/deletable per service (prod backlog); data residency via region pinning |
| PCI DSS scope | No PAN/CVC stored, logged or sent to the LLM; production uses a tokenizing PSP (Stripe/Adyen) so we stay SAQ-A |
| Availability | 99.9% for quote/policy/payment; agent degradable (portal works if agent is down) |
| Latency | p95 < 300 ms for CRUD routes; agent first reply p95 < 15 s |
| Audit | Claims decisions record actor + notes + timeline; agent runs, tool calls, confirmations stored |
| Scalability | Stateless services, horizontal scaling; DB per service |
| Operability | `/health` per service, structured logs with request id, CI/CD with rollback |
| AI safety | Role-scoped tools, confirmation gate, step & token caps, refusal handling with fallback, prompt-injection hygiene |

## Out of scope (v1)
Real PSP integration, document uploads for claims, reinsurance, broker/agent commissions, multi-currency, email/SMS notifications.
