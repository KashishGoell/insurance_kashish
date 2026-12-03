# AWS target — key decisions (ADR summary)

> Target-state architecture for running InsureCo on AWS. The **current** contracts remain in [`../02-architecture.md`](../02-architecture.md); each roadmap phase moves a piece of this design into that file (contract first), then into code.
> Every other doc in `docs/aws/`, the Terraform in `infra/terraform/` and the charts in `deploy/helm/` follow the names fixed here.

| # | Decision | Choice | Why / trade-off |
|---|---|---|---|
| D1 | Regions | **ap-south-1 (Mumbai)** primary, **ap-south-2 (Hyderabad)** DR (warm standby) | IRDAI data-localisation: policyholder data stays in India. DR in-country. |
| D2 | Naming | prefix `insureco`, envs `dev` / `staging` / `prod`; one AWS account per env (AWS Organizations + Control Tower), plus `shared` (ECR, CI roles) and `security` (log archive, GuardDuty admin) accounts | Blast-radius isolation; SCPs enforce region pinning. |
| D3 | LLM | **Claude Opus 5.5 on Amazon Bedrock** (Mantle endpoint, model id `anthropic.claude-opus-5-5`), adaptive thinking, effort `medium`. Haiku 5.5 (`anthropic.claude-haiku-5-5`) for cheap sub-tasks (query rewrite, re-rank, classification). | Keeps the existing harness (it speaks the Messages API); traffic stays in-account over a VPC endpoint. **Bedrock has no server-side `fallbacks`** → harness registers the SDK's client-side `BetaRefusalFallbackMiddleware` instead (CLAUDE.md rule amended for the Bedrock path). No `inference_geo` / Batches on Bedrock. **Verify** model availability in ap-south-1 before go-live; if only a cross-region inference profile exists, get a compliance sign-off because inference may leave India. |
| D4 | Embeddings | **Amazon Titan Text Embeddings V2** (1024-d, normalised) on Bedrock; Cohere Embed Multilingual as an option for Hindi/regional-language content | Anthropic has no embedding model. Dimension fixed at 1024 in the vector index. |
| D5 | Vector + keyword search | **Amazon OpenSearch Service** (managed domain, VPC, 3 AZ, k-NN `faiss` HNSW) — one engine for BM25 + vector + hybrid (search pipeline with normalisation) | Hybrid search and search pipelines need a managed domain (not Serverless). |
| D6 | Relational | **Amazon RDS for PostgreSQL 16**, Multi-AZ, KMS, PITR 35 d. **Database-per-service** = a separate database + login role per service on the shared instance (prod can split hot services onto their own instance later). RDS Proxy in front. | Keeps the repo rule "never read another service's DB". |
| D7 | Cache | **ElastiCache (Valkey/Redis 7) cluster mode**, TLS + AUTH, 2 shards × 2 replicas in prod | Sessions, rate-limit counters, read-through cache. |
| D8 | Events | **Amazon MSK** (provisioned, Kafka 3.7, 3 brokers / 3 AZ, IAM auth, TLS). **Transactional outbox** in each service DB → relay → Kafka. Topics `insureco.<domain>.events.v1`. Schemas in **AWS Glue Schema Registry** (JSON Schema). | No dual-write; consumers idempotent on `event_id`. |
| D9 | Object storage | **S3** buckets: `documents` (policy + claim docs, quarantine/clean prefixes), `knowledge-base`, `audit-archive` (Object Lock, compliance mode, 7 y), `logs`. SSE-KMS, Block Public Access, TLS-only policy. | |
| D10 | Compute | **Amazon EKS 1.31**, Karpenter for nodes (Graviton m7g/c7g; on-demand for stateful-ish, spot for stateless), managed add-ons, Pod Identity for AWS access | |
| D11 | Edge | Route 53 → CloudFront (SPA from S3 + `/api/*` to ALB origin) → AWS WAF (managed OWASP rules, rate rules, geo, bot control) → ALB (AWS Load Balancer Controller, TLS 1.2+ ACM) | Shield Advanced on prod. ALB only accepts CloudFront (prefix list + secret header). |
| D12 | In-cluster gateway | **Envoy Gateway** (Gateway API) as the `api-gateway`: JWT validation against Cognito JWKS, route by prefix, global rate limit backed by Redis, request size limits, `x-request-id`. Aggregation for dashboards lives in a small **`bff_service`** (phase 3). | Config, not code, for the edge concerns. |
| D13 | Identity | **Amazon Cognito** user pool, OAuth2/OIDC (auth code + PKCE for web/mobile), MFA (TOTP required for staff; optional SMS/TOTP for customers), groups = roles. Service-to-service: Cognito M2M client credentials (scoped) **and** mesh mTLS. | Replaces HS256 `JWT_SECRET`; RS256 + JWKS. |
| D14 | Roles (RBAC) | `customer`, `insurance_agent`, `claims_officer`, `underwriter`, `operations`, `admin` (+ `service`). ABAC attributes: `branch`, `region`, `product_lines`, `authority_limit` (INR), `assigned_customer_ids` via agency. | `insurance_agent` (human sales agent) never shortened to `agent`, to avoid confusion with the AI agent. |
| D15 | Zero trust in cluster | **Istio ambient mode** (mTLS everywhere, L4/L7 `AuthorizationPolicy` per service identity) + default-deny `NetworkPolicy` | |
| D16 | Secrets & keys | AWS Secrets Manager + External Secrets Operator; KMS CMKs per data class (`rds`, `s3-docs`, `opensearch`, `msk`, `logs`, `secrets`) | |
| D17 | Payments | PSP tokenisation (Razorpay / PayU / Stripe India): UPI, cards, net-banking via the PSP's hosted fields/intents. Only PSP tokens + last4 reach our systems. | PCI-DSS SAQ-A; RBI e-mandate rules for auto-renewal. |
| D18 | CI/CD | GitHub → GitHub Actions (OIDC to AWS, no static keys) → build + test → Snyk (SCA, SAST, container, IaC) + gitleaks + Trivy → ECR (immutable tags, cosign signed, SBOM) → **Helm** deploy to EKS (dev auto, staging on merge, prod on tag with manual approval). Kyverno verifies image signatures in-cluster. | Keeps the existing Snyk gates (docs/07). |
| D19 | Observability | OpenTelemetry Collector (ADOT) → **X-Ray** traces, **CloudWatch** logs/alarms; **Amazon Managed Prometheus** + **Amazon Managed Grafana** for metrics/dashboards; audit + security logs to the `security` account (CloudTrail org trail, S3 Object Lock) | |
| D20 | Services | 9 deployable services + gateway (table below) | |

## Service catalogue (target)

| Service | Package | Status | Owns (own DB) | Prefix | Publishes |
|---|---|---|---|---|---|
| api-gateway | Envoy Gateway config (`deploy/helm/platform`) | new (replaces nginx) | — | `/api/*` | — |
| identity-service | `services/auth_service` → renamed `identity_service` | evolve | user profiles, role assignments, ABAC attributes, consents | `/api/identity` (alias `/api/auth`) | `identity.events.v1` |
| policy-service | `services/policy_service` | evolve | products, policies, endorsements, renewals | `/api/products`, `/api/policies` | `policy.events.v1` |
| underwriting-service | `services/quote_service` → `underwriting_service` | evolve | quotes, rating, UW referrals/decisions | `/api/quotes`, `/api/underwriting` | `underwriting.events.v1` |
| claims-service | `services/claims_service` | evolve | claims, claim events, assessments, pre-auths | `/api/claims` | `claim.events.v1` |
| payment-service | `services/payment_service` | evolve | invoices, payments, mandates, refunds, payouts | `/api/billing` | `payment.events.v1` |
| document-service | `services/document_service` | **new** | document metadata, OCR results, verifications | `/api/documents` | `document.events.v1` |
| notification-service | `services/notification_service` | **new** | templates, notifications, preferences | `/api/notifications` | `notification.events.v1` |
| knowledge-service (RAG) | `services/knowledge_service` | **new** | KB sources, ingestion jobs, chunk registry | `/api/knowledge` | `knowledge.events.v1` |
| agent-service | `services/agent_service` | evolve | sessions, runs, tool calls, pending actions, HITL tasks | `/api/agent` | `agent.events.v1` |
| bff-service | `services/bff_service` | new (phase 3) | — (read-only aggregation) | `/api/bff` | — |

Every service publishes to `audit.events.v1` as well.

Kubernetes namespaces: `insureco` (apps), `insureco-jobs` (ingestion/outbox-relay/migrations), `gateway`, `istio-system`, `observability`, `external-secrets`, `karpenter`, `kyverno`.
