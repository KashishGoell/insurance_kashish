---
name: insurance-domain
description: Domain knowledge for this insurance platform — product lines, rating factors, underwriting declines, policy/claim/invoice lifecycles, fraud rules, payment rules and glossary. Use when writing business logic, tests, prompts or answering domain questions.
---

# Insurance domain

The executable truth is in code (`quote_service/rating.py`, claims fraud rules); the contract truth is `docs/02-architecture.md`. Keep all three consistent.

## Products (seeded)
| Code | Line | base_rate (annual per 100k coverage) |
|---|---|---|
| AUTO-STD | auto | 1800 |
| HOME-PLUS | home | 350 |
| HEALTH-SILVER | health | 2400 |
| LIFE-TERM20 | life | 220 |

## Rating
`premium = base_rate × (coverage/100000) × risk_factor × deductible_factor × (term_months/12)` (2dp)

- **Deductible factor**: 0→1.10, ≤500→1.00, ≤1000→0.92, ≤2500→0.85, else 0.80
- **Auto** `{driver_age, vehicle_year, accidents_last_5y}`: age<25 ×1.6, >70 ×1.3; vehicle >10y ×1.15; ×(1+0.25·accidents). Decline: accidents≥4 or age<18
- **Home** `{property_age, location_risk, has_alarm}`: age>40 ×1.25; medium ×1.2, high ×1.6; alarm ×0.9
- **Health** `{age, smoker, pre_existing_conditions}`: <30 ×0.8, <45 ×1.0, <60 ×1.4, else ×2.0; smoker ×1.5; ×(1+0.15·conditions). Decline: age>80
- **Life** `{age, smoker}`: ×(1+max(0,age−30)·0.06); smoker ×2.0. Decline: age>75 or <18

Declined quotes have `eligible=false`, `status=declined`, `decline_reasons`.

## Lifecycles
- **Quote**: `open → accepted | declined | expired` (30 days). Accept ⇒ policy `pending_payment` + first invoice.
- **Policy**: `pending_payment → active` (on invoice paid) `→ cancelled | expired`.
- **Invoice**: `open → paid | void`, due in 14 days.
- **Claim**: `submitted → under_review → approved → paid` or `→ rejected`. Only on `active` policies, incident within the policy term, amount ≤ coverage.

## Fraud score (0–100, flagged ≥ 50)
+30 amount > 80% coverage · +25 incident within 30 days of policy start · +20 ≥2 prior claims on the policy · +15 filed >180 days after incident · +10 description < 30 chars.
Flags are *signals for a human adjuster*, never an automatic rejection.

## Settlement
`approved_amount ≤ min(amount_claimed, coverage_amount − deductible)`. Approval creates a payout in payment-service and moves the claim to `paid`.

## Payments
Mock gateway: Luhn-valid card required; card ending `0002` is declined (HTTP 402); `4242 4242 4242 4242` succeeds. Store **last4 only**. Successful payment activates the policy.

## Glossary
- **Premium** — price of cover for the term. **Coverage / sum insured** — max payable. **Deductible** — amount the insured bears per claim.
- **Underwriting** — deciding whether/at what price to insure. **Adjuster** — admin who reviews claims.
- **Payout / settlement** — money paid on an approved claim. **Term** — policy duration in months.
