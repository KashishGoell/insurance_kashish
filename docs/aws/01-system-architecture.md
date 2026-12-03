# 01 — System, AWS deployment & Kubernetes architecture

Names and choices come from [00-decisions.md](00-decisions.md).

## 1. Complete system architecture

```mermaid
flowchart TB
  subgraph Clients
    WEB[React + TS web<br/>customer · agent · officer · UW · ops · admin]
    MOB[React Native app<br/>Android · iOS]
  end

  subgraph Edge["Edge (AWS global / public subnets)"]
    R53[Route 53] --> CF[CloudFront<br/>SPA + /api/*]
    CF --> WAF[AWS WAF<br/>OWASP · bot · rate · geo]
    WAF --> ALB[ALB · TLS 1.2+]
    COG[Cognito<br/>OIDC · MFA · groups]
  end

  subgraph EKS["Amazon EKS (private app subnets) — Istio ambient mTLS"]
    GW[api-gateway<br/>Envoy Gateway<br/>JWT · rate limit · routing]
    BFF[bff-service]
    ID[identity-service]
    POL[policy-service]
    UW[underwriting-service<br/>rating · referrals]
    CLM[claims-service<br/>workflow · fraud score]
    PAY[payment-service]
    DOC[document-service<br/>upload · OCR · extract]
    NOT[notification-service]
    KS[knowledge-service<br/>RAG]
    AGT[agent-service<br/>Claude + harness]
    RELAY[outbox relays / KEDA consumers]
  end

  subgraph Data["Private data subnets"]
    RDS[(RDS PostgreSQL<br/>DB per service)]
    OS[(OpenSearch<br/>BM25 + k-NN)]
    RED[(ElastiCache<br/>Valkey)]
    MSK[[Amazon MSK<br/>Kafka]]
    S3[(S3<br/>docs · KB · audit)]
  end

  subgraph AI["AWS AI services (VPC endpoints)"]
    BR[Bedrock<br/>Claude Opus 5.5 · Haiku 5.5<br/>Titan Embed v2]
    TX[Textract]
  end

  subgraph Ext["External integrations (via egress gateway / NAT, allow-listed)"]
    HOSP[Hospital network / TPA<br/>cashless · pre-auth]
    PSP[PSP: UPI · cards · net-banking]
    KYC[KYC: Aadhaar eKYC · PAN · CKYC]
    MSG[Email SES · SMS · WhatsApp BSP]
    FRAUD[Fraud / risk bureau]
    REG[IRDAI reporting]
  end

  WEB & MOB --> R53
  WEB & MOB -.login.-> COG
  ALB --> GW
  GW -.JWKS.-> COG
  GW --> BFF & ID & POL & UW & CLM & PAY & DOC & NOT & KS & AGT
  AGT -->|tools, user token| POL & UW & CLM & PAY & DOC & KS
  AGT --> BR
  KS --> OS & BR
  DOC --> S3 & TX
  ID & POL & UW & CLM & PAY & DOC & NOT & KS & AGT --> RDS
  GW & ID & AGT --> RED
  RELAY --> MSK
  MSK --> NOT & KS & CLM & POL & PAY
  CLM --> HOSP & FRAUD
  PAY --> PSP
  ID --> KYC
  NOT --> MSG
  POL & CLM -.reports.-> REG
```

**Interaction styles**

| Style | Used for | Mechanism |
|---|---|---|
| Sync, user-delegated | reads, user-initiated writes, AI agent tools | HTTPS through gateway or in-mesh, **user's Cognito token forwarded** |
| Sync, system | workflow steps that must complete in-request (quote accept → create policy) | M2M token (Cognito client credentials, scope per target) + mesh mTLS |
| Async events | state changes others react to (claim approved → payout, notify, re-index, audit) | **outbox → Kafka**, consumer idempotent on `event_id` |
| Batch / scheduled | renewals, mandate debits, KB re-ingestion, regulatory reports | Kubernetes CronJobs in `insureco-jobs` |

## 2. AWS deployment architecture

```mermaid
flowchart TB
  subgraph Org["AWS Organization (Control Tower)"]
    subgraph SEC["security account"]
      CT[CloudTrail org trail] --> LA[(S3 log archive<br/>Object Lock)]
      GD[GuardDuty admin] & SH[Security Hub admin]
    end
    subgraph SHR["shared account"]
      ECR[(ECR + cosign sigs)]
      OIDC[GitHub OIDC roles]
    end
    subgraph PROD["prod account — ap-south-1"]
      subgraph VPC["VPC 10.40.0.0/16 · 3 AZ"]
        PUB[public /20 ×3<br/>ALB · NAT]
        APP[private-app /18 ×3<br/>EKS nodes · pods]
        DAT[private-data /22 ×3<br/>RDS · Redis · OpenSearch · MSK]
        VPCE[VPC endpoints<br/>S3 · ECR · STS · KMS · Secrets · Logs · Bedrock · Textract]
      end
      CFX[CloudFront + WAF + Shield Adv.]
      COGP[Cognito]
      KMS[KMS CMKs per data class]
      S3P[(S3 buckets)]
    end
    subgraph DR["prod account — ap-south-2 (warm standby)"]
      RDSR[(RDS cross-region replica)]
      S3R[(S3 CRR)]
      EKSDR[EKS scaled to min]
    end
  end
  CFX --> PUB
  PUB --> APP --> DAT
  APP --> VPCE
  RDSR -.async.- DAT
  S3R -.CRR.- S3P
```

| Layer | Prod sizing (start) | HA |
|---|---|---|
| EKS | system MNG 3× m7g.large; Karpenter pools: `general` (m7g/c7g, on-demand), `spot-stateless` (spot) | 3 AZ, topology spread, PDBs |
| RDS PostgreSQL 16 | db.r7g.xlarge Multi-AZ, RDS Proxy (IAM auth; `<svc>_svc` users on `<svc>_db`) | PITR 35 d, cross-region replica |
| OpenSearch | 3× r7g.xlarge.search data + 3× m7g.large.search masters, 3 AZ | snapshots to S3 hourly |
| ElastiCache Valkey | cache.r7g.large, 2 shards × 2 replicas | auto-failover |
| MSK | 3× kafka.m7g.large, 500 GB each, 3 AZ, RF 3, min ISR 2, no topic auto-create | |
| S3 | Standard → IA after 90 d; audit: Object Lock 7 y | CRR to ap-south-2 |

**DR**: RPO ≤ 5 min (RDS replica lag, S3 CRR, MSK → MirrorMaker 2 for audit topic only), RTO ≤ 1 h (promote replica, scale DR EKS via Karpenter, Route 53 failover record). Rehearsed quarterly.

## 3. Network design

| Subnet tier | Contents | Ingress allowed from | Egress |
|---|---|---|---|
| public | ALB, NAT GW | CloudFront origin-facing prefix list only, :443 | — |
| private-app | EKS nodes/pods | ALB SG → pod :8000 (target type `ip`) | VPC endpoints; NAT only to allow-listed external integrations (egress via Istio egress gateway with FQDN policy) |
| private-data | RDS, Redis, OpenSearch, MSK | **only** from EKS node/pod SGs (security groups for pods) on the specific port | none |

- NACLs: data tier denies all from public subnets; ephemeral ports allowed only within VPC CIDR.
- ALB requires a CloudFront-injected secret header (rotated) in addition to the prefix list.
- No public endpoints on any data store; EKS API endpoint private + public restricted to the CI runner / VPN CIDR.
- VPC Flow Logs → CloudWatch + S3 (security account).

## 4. Kubernetes microservice architecture

```mermaid
flowchart LR
  subgraph ns-gateway["ns: gateway"]
    EG[Envoy Gateway<br/>Gateway + HTTPRoutes<br/>SecurityPolicy JWT · RateLimit]
  end
  subgraph ns-app["ns: insureco (Istio ambient)"]
    direction TB
    S1[identity] & S2[policy] & S3[underwriting] & S4[claims] & S5[payment]
    S6[document] & S7[notification] & S8[knowledge] & S9[agent] & S10[bff]
  end
  subgraph ns-jobs["ns: insureco-jobs"]
    J1[outbox-relay per service]
    J2[kb-ingestion workers · KEDA]
    J3[CronJobs: renewals · mandates · reports]
    J4[migration Jobs · Helm pre-upgrade]
  end
  subgraph ns-platform["platform namespaces"]
    P1[istio-system · ztunnel · waypoints]
    P2[external-secrets]
    P3[kyverno]
    P4[karpenter]
    P5[observability: ADOT · fluent-bit · prometheus agent]
  end
  EG --> ns-app
  ns-app --> ns-jobs
```

Per service (from the `deploy/helm/insureco-service` chart):

- `Deployment` (min 2 replicas prod, 3 for gateway/agent/claims), `Service`, `ServiceAccount` bound to an **EKS Pod Identity** IAM role with only that service's AWS permissions (e.g. only `document-service` can write the documents bucket; only `agent-service` and `knowledge-service` can invoke Bedrock).
- `HPA` on CPU + custom metric (RPS); **KEDA** `ScaledObject` on Kafka lag for consumers.
- `PodDisruptionBudget`, zone topology spread, `NetworkPolicy` default-deny + documented edges, Istio `AuthorizationPolicy` (principal = SA of each allowed caller).
- `ExternalSecret` → DB credentials (IAM auth preferred), PSP keys, etc.
- Pod security: non-root 10001, read-only root FS, drop ALL caps, seccomp `RuntimeDefault`; Kyverno enforces it and verifies cosign signatures.
- Probes on `/health` (liveness) and `/ready` (readiness: DB + required deps).

Allowed synchronous edges (anything else is denied by mesh + NetworkPolicy):

| From | To |
|---|---|
| api-gateway | all public services |
| underwriting | policy, payment |
| payment | policy |
| claims | policy, payment, document |
| agent | policy, underwriting, claims, payment, document, knowledge, identity (read) |
| bff | identity, policy, claims, payment (read) |
| all | Kafka (MSK), own DB, Redis (gateway/identity/agent only) |

## 5. Folder structure (target)

```
insurance/
├── CLAUDE.md · README.md · ruff.toml · docker-compose.yml
├── docs/
│   ├── 01..08-*.md                    # lifecycle docs (current contracts in 02)
│   └── aws/                           # this target architecture
├── services/
│   ├── common/insurance_common/       # + cognito_jwt.py, outbox.py, kafka.py, otel.py, abac.py
│   ├── auth_service/ → identity_service/
│   ├── policy_service/  quote_service/ → underwriting_service/
│   ├── claims_service/  payment_service/
│   ├── document_service/              # new
│   ├── notification_service/          # new
│   ├── knowledge_service/             # new: ingestion/ retrieval/ api
│   ├── agent_service/                 # harness/, context/, evals/, + bedrock llm client
│   └── bff_service/                   # phase 3
├── frontend/                          # React + TS (web)
├── mobile/                            # React Native (Expo) — phase 4
├── packages/api-client/               # OpenAPI-generated TS client shared by web + mobile
├── contracts/
│   ├── openapi/<service>.yaml         # generated from FastAPI, diffed in CI
│   └── events/<topic>.schema.json     # Glue Schema Registry source
├── infra/terraform/
│   ├── bootstrap/                     # state bucket
│   ├── modules/<network|eks|rds|...>/
│   ├── stack/                         # composes all modules for one env
│   └── envs/<shared|dev|staging|prod>/  # shared = ECR + CI push role
├── deploy/
│   ├── helm/insureco-service/         # reusable service chart
│   ├── helm/insureco/                 # umbrella + values-<env>.yaml
│   ├── helm/platform/                 # add-ons: LBC, Karpenter, Envoy GW, Istio, ESO, Kyverno, ADOT
│   └── k8s/                           # legacy kustomize (pre-AWS)
├── gateway/                           # legacy nginx (local docker-compose only)
├── scripts/
└── .github/workflows/                 # ci · build-push · deploy-eks · infra · (legacy) deploy
```

## 6. Technology stack per component

| Component | Choice | Alternatives considered |
|---|---|---|
| Web | React 18 + TypeScript + Vite, TanStack Query, react-router, OIDC via `oidc-client-ts` (Cognito Hosted UI, PKCE) | Next.js (SSR not needed behind CloudFront) |
| Mobile | React Native (Expo, EAS builds), `react-native-app-auth` (PKCE), SecureStore for tokens, certificate pinning | Flutter |
| Services | Python 3.13, FastAPI, SQLAlchemy 2 + Alembic, Pydantic v2, httpx | Java/Spring for payment if org prefers |
| Kafka client | `aiokafka` + AWS MSK IAM SASL signer; outbox relay as a sidecar-less Deployment | Debezium CDC (more infra) |
| AI | Anthropic Python SDK `AnthropicBedrockMantle` → Claude Opus 5.5; Haiku 5.5 helpers; Titan Embed v2 via `boto3 bedrock-runtime` | Bedrock Knowledge Bases (less control over chunking/citations/ACL filters) |
| OCR | Amazon Textract (AnalyzeDocument: FORMS, TABLES, QUERIES) | Tesseract (self-hosted) |
| Gateway | Envoy Gateway (Gateway API) | Kong, AWS API Gateway (extra hop, cost) |
| Mesh | Istio ambient | Linkerd, VPC Lattice |
| Policy engine (ABAC) | in-process `insurance_common.abac` rules now; **Amazon Verified Permissions (Cedar)** in phase 3 | OPA |
| Workflow (claims, UW referrals) | state machine in service DB + Kafka; long-running human tasks as rows in `*_tasks` tables | AWS Step Functions, Temporal (if workflows grow) |
| IaC | Terraform ≥ 1.10, AWS provider 6.x | CDK |
| Deploy | Helm 3 via GitHub Actions; optional Argo CD later | |
| Observability | ADOT → X-Ray + CloudWatch; AMP + AMG; Fluent Bit | Datadog |
| Security scans | Snyk (SCA, SAST, container, IaC), gitleaks, Trivy, checkov | |
