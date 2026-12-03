# 08 — Production-ready implementation roadmap

Each phase follows the repo lifecycle: **contract in `docs/02-architecture.md` first → code → tests + evals → security review → deploy**. Phases are sequential where noted, and work inside a phase can run in parallel. Durations assume one team of about 6 engineers (4 backend/platform, 1 frontend/mobile, 1 ML/AI) plus part-time security and QA.

```mermaid
gantt
  dateFormat  YYYY-MM-DD
  title InsureCo AWS roadmap (indicative)
  section Phase 0 Foundations
  AWS org, accounts, SCPs, Terraform bootstrap      :p0a, 2027-01-04, 3w
  VPC, EKS, RDS, Redis, ECR, CI OIDC (dev)          :p0b, after p0a, 3w
  section Phase 1 Lift existing platform
  Postgres + Alembic, Helm, Envoy GW, Cognito       :p1a, after p0b, 4w
  Staging + prod infra, observability, WAF          :p1b, after p0b, 4w
  Go-live v1 (current features on AWS)              :milestone, m1, after p1a, 0d
  section Phase 2 Events and documents
  MSK + outbox, notification-service               :p2a, after m1, 4w
  document-service (S3, malware, Textract)          :p2b, after m1, 4w
  Claims workflow v2 (docs, tasks, ABAC roles)      :p2c, after p2b, 3w
  section Phase 3 AI and RAG
  knowledge-service ingestion + OpenSearch          :p3a, after m1, 5w
  Agent on Bedrock + search_knowledge + citations   :p3b, after p3a, 3w
  Comparison, recommendations, escalation, evals    :p3c, after p3b, 3w
  section Phase 4 Integrations and channels
  PSP (UPI, cards, net-banking), mandates, refunds  :p4a, after p2a, 5w
  KYC, hospital/TPA cashless, fraud bureau          :p4b, after p2c, 6w
  React Native app, BFF                             :p4c, after p3b, 6w
  section Phase 5 Hardening
  DR region, chaos, VAPT, IRDAI audit, canary       :p5, after p4b, 4w
```

## Phase 0: Foundations (≈ 6 weeks)
**Goal:** an empty but secure AWS landing zone with a working pipeline.
- AWS Organizations / Control Tower with accounts `security`, `shared`, `dev`, `staging`, `prod`. SCPs enforce region pinning and deny disabling CloudTrail/GuardDuty.
- `infra/terraform/bootstrap` (state bucket), then `envs/dev`: network, KMS, EKS, RDS, ElastiCache, ECR, github-oidc, security-baseline.
- `infra.yml` + `build-push.yml` workflows run. Images are signed and in ECR.
- **Exit:** `terraform plan` is clean in dev, the EKS cluster runs platform add-ons (LBC, Karpenter, ESO, Kyverno, ADOT), and checkov/Snyk IaC have no high findings.

## Phase 1: Lift the existing platform onto AWS (≈ 4–5 weeks)
**Goal:** today's six services run on EKS in prod with enterprise identity, without new features.
- `insurance_common`: Postgres support, Alembic per service, `numeric` money, `cognito_jwt` (RS256/JWKS) alongside HS256 for local dev, OTel + JSON logging, `/ready`.
- Cognito user pool with groups. Map `client → customer` and `admin → admin`, and add the 4 staff roles to RBAC guards (route level).
- Helm umbrella chart replaces `deploy/k8s` kustomize. Envoy Gateway replaces nginx in-cluster. Keep nginx for docker-compose.
- Agent: `AGENT_PROVIDER=bedrock` using `AnthropicBedrockMantle` + client-side refusal fallback; mock mode unchanged for CI.
- CloudFront + WAF + ALB; observability stack, dashboards 1 & 5, SLO alerts.
- **Exit:** the README happy path passes on staging and prod, k6 load test at 2× peak passes, the go-live checklist in `docs/08-production.md` is green, and a rollback has been rehearsed.

## Phase 2: Event-driven core and documents (≈ 7 weeks)
- MSK + Glue Schema Registry. `insurance_common.outbox` + relay. Move cross-service side effects to events (payment→policy activate, claim approved→payout, all→notification, all→audit) and keep the HTTP routes for ops.
- **notification-service** (SES email, SMS via DLT-registered provider, WhatsApp BSP, in-app, push).
- **document-service**: pre-signed uploads, GuardDuty S3 malware protection, Textract, extraction.
- Claims workflow v2: documents checklist and verification, review tasks, assignment, ABAC authority limits, `If-Match`. Underwriting referrals (rename quote → underwriting service).
- Audit pipeline: Firehose → S3 Object Lock + audit DB + admin audit UI.
- **Exit:** no synchronous side effects on the money path, and DLQ replay is tested.

## Phase 3: AI policy and claims assistants with RAG (≈ 8 weeks, can start after Phase 1)
- **knowledge-service**: ingestion workers (PDF/DOCX/TXT/images), metadata extraction, two-pass chunking, Titan v2 embeddings, OpenSearch hybrid search pipeline, ACL filters, citation resolver. Seed the KB with product wordings, claims guide, FAQs and the UW manual.
- Agent tools: `search_knowledge`, `compare_policies`, `recommend_plans`, `get_claim_requirements`, `explain_claim_decision`, `escalate_to_human`, `suggest_reply`, plus role-specific toolsets for insurance agents, officers and underwriters. Each tool goes through the `agent-tool` skill with an offline eval.
- Groundedness check, streaming endpoint, citations UI, feedback endpoint, AI dashboard.
- Eval suites: retrieval recall@8 ≥ 0.9, grounded answers ≥ 95% with 0 coverage hallucinations, red team with 0 leaks.
- **Exit:** DPIA updated for the AI assistant, compliance sign-off on Bedrock region/residency, and an A/B pilot with 5% of customers.

## Phase 4: Integrations and channels (≈ 8 weeks)
- PSP integration: hosted checkout (UPI intent/collect, cards, net-banking), webhooks, refunds, payouts, **UPI AutoPay / card e-mandates** for auto-renewal with RBI pre-debit notices. Remove the mock `/pay` from prod builds.
- KYC (Aadhaar via licensed KUA/provider, PAN verification, CKYC), hospital network / TPA cashless pre-auth API (mTLS), fraud/risk bureau, IRDAI regulatory reporting jobs.
- **React Native app** (customer first: policies, pay, claim with camera upload, chat), BFF service, push notifications.
- Agent dashboard features for insurance agents (book, renewals due, interactions).

## Phase 5: Hardening and scale (≈ 4 weeks, then continuous)
- DR in ap-south-2: RDS cross-region replica, S3 CRR, IaC applied, failover game day (RTO ≤ 1 h, RPO ≤ 5 min).
- Argo Rollouts canary, chaos tests (AZ loss, MSK broker loss, Bedrock throttling).
- External VAPT, IRDAI cyber security audit, PCI SAQ-A attestation, SOC 2 readiness.
- Amazon Verified Permissions (Cedar) for ABAC, cost optimisation (Graviton/spot, Savings Plans, prompt-cache tuning, effort per route).

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Claude Opus 5.5 / Titan v2 not available in ap-south-1 without cross-region inference | Validate in Phase 0. If unavailable, record a compliance decision, or use Claude Platform on AWS / a cross-region profile with an approved DPA. The harness abstracts the provider. |
| Event-driven migration causes double processing | outbox + `processed_events` idempotency, contract tests, DLQ with replay tooling |
| RAG gives wrong coverage answers | grounding + citations + groundedness check + escalation; evals gate releases; disclaimers |
| Scope creep (11 services, mobile, many integrations) | phase exits are hard gates. Phase 1 ships value with zero new features. |
| Cost (MSK, OpenSearch, NAT, Bedrock) | right-size dev (single-AZ, serverless/smaller), prompt caching, per-user budgets, Graviton, scheduled dev shutdown |

## Definition of done (every phase)
Contracts updated in `docs/02-architecture.md` · unit + contract tests · agent evals for new tools · `contract-checker` and `security-reviewer` subagents clean · Snyk/Trivy/checkov gates green · dashboards + alerts for new components · runbook entries · deployed to staging with smoke + e2e · prod via tag with approval.
