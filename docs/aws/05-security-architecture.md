# 05 — Security architecture (defence in depth, zero trust)

## 1. Layered view

```mermaid
flowchart TB
  subgraph L1["1 · Edge"]
    A1[Route 53 DNSSEC] --> A2[CloudFront<br/>TLS 1.2+ · HSTS · security headers]
    A2 --> A3[AWS WAF: Core rule set, Known bad inputs, SQLi,<br/>IP reputation, Bot Control, rate-based, geo]
    A3 --> A4[Shield Advanced]
  end
  subgraph L2["2 · Identity"]
    B1[Cognito: OIDC auth-code + PKCE<br/>MFA: TOTP required for staff · adaptive auth]
    B2[Short-lived access tokens 15 min<br/>refresh rotation · device tracking]
    B3[M2M client credentials, scope per service]
  end
  subgraph L3["3 · Gateway"]
    C1[Envoy: JWT verify · route RBAC by group<br/>rate limit · body size · CORS allow-list]
  end
  subgraph L4["4 · Service mesh & network"]
    D1[Istio ambient mTLS<br/>AuthorizationPolicy per SA]
    D2[NetworkPolicy default-deny]
    D3[SG for pods · NACLs · private subnets · VPC endpoints]
  end
  subgraph L5["5 · Application"]
    E1[RBAC route guards + ABAC resource checks<br/>404 on others' records]
    E2[Pydantic validation · parameterised SQL · output encoding]
    E3[AI guardrails: tool role-scoping, confirmation gate,<br/>untrusted-result wrapping, PII/PAN redaction, budgets]
  end
  subgraph L6["6 · Data"]
    F1[KMS CMKs per data class · RDS/OpenSearch/MSK/Redis/S3 encryption]
    F2[Field-level encryption for DOB, health data · hashed lookups]
    F3[No PAN/CVV, no Aadhaar number stored · PSP tokens only]
    F4[S3 Object Lock audit · backups encrypted · PITR]
  end
  subgraph L7["7 · Detect & respond"]
    G1[CloudTrail org trail · VPC Flow Logs · WAF logs]
    G2[GuardDuty incl. EKS runtime + S3 malware · Security Hub · Config rules · Inspector · Macie]
    G3[Security Lake / SIEM → alerts → on-call · runbooks]
  end
  L1 --> L2 --> L3 --> L4 --> L5 --> L6
  L7 -.observes.- L1 & L3 & L4 & L5 & L6
```

## 2. Identity and access

### Authentication
- **Customers**: Cognito user pool. Sign-in by email/phone + password, or passwordless with email/SMS OTP. MFA is optional but **required for payments over ₹1 lakh and for claim submission over ₹5 lakh** (step-up: the gateway checks `auth_time` + `amr`). Advanced security (compromised credentials, adaptive risk) is on enforced mode.
- **Staff**: a separate app client federated to the corporate IdP (SAML/OIDC, e.g. Entra ID / Okta) with MFA enforced at the IdP. Sessions are 8 h max with re-auth for admin actions.
- **Mobile**: auth-code + PKCE through the system browser, tokens in Keychain/Keystore, refresh-token rotation, jailbreak/root detection, certificate pinning on the API domain.
- **Services**: Cognito M2M client credentials with scope per target (`policy/activate`, `payment/payout.create`). Mesh mTLS (SPIFFE identity per service account) is the second factor. This replaces today's HS256 `service_token()`. HS256 + `JWT_SECRET` stays for local dev only.

### Authorization: RBAC + ABAC

| Permission (examples) | customer | insurance_agent | claims_officer | underwriter | operations | admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| policies:read | own | own book | ✓ (line) | ✓ (line) | ✓ | ✓ |
| policies:create/endorse | buy via quote | own book | | | ✓ | ✓ |
| claims:create | own | for own book | | | on behalf | |
| claims:review/decide | | | ✓ ≤ authority_limit | | | |
| documents:verify | | | ✓ | ✓ (UW docs) | ✓ | |
| underwriting:decide | | | | ✓ ≤ authority_limit | | |
| uw-rules:write | | | | propose | | ✓ (4-eyes) |
| users/roles:manage | | | | | | ✓ |
| config/monitoring | | | | | read | ✓ |
| agent:chat | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

ABAC rules live in `insurance_common.abac` as pure functions with unit tests and move to Amazon Verified Permissions (Cedar) in phase 3:
- `resource.customer_id == principal.sub`, or `principal.role == insurance_agent && resource.customer_id ∈ principal.book`;
- `resource.line ∈ principal.product_lines` for claims officers and underwriters;
- `resource.amount ≤ principal.authority_limit` for decide actions (above the limit the action creates a senior-review task);
- separation of duties: the officer who reviewed a claim over ₹10 lakh cannot also approve it, and no one may act on a policy or claim where they are the customer.

The AI agent inherits exactly the caller's permissions, because it forwards the user's token. It never holds an M2M credential for domain writes.

## 3. Data protection

| Data | Classification | Control |
|---|---|---|
| Card PAN/CVV | PCI | **Never enters our systems.** PSP-hosted fields, and we store the token + last4. Log scrubbers and LLM redaction drop 13–19 digit Luhn-valid sequences. |
| Aadhaar number | Restricted (UIDAI) | Never stored. Only the KYC provider's reference token is kept, and masked display is XXXX-XXXX-1234 if the provider returns it. |
| PAN (tax id) | Confidential | last4 + HMAC hash |
| Health data (diagnosis, discharge summaries) | Sensitive personal data | `documents` bucket + field-level encryption in claims. Access is logged, Macie classified, and the data is sent to the LLM only redacted to what the task needs. |
| Contact data | Personal | encrypted at rest. Masked in logs and LLM context (`guardrails.redact`). |
| Audit logs | Compliance | S3 Object Lock 7 y, separate security account, read-only for auditors |

- **Encryption at rest**: KMS CMKs per data class with yearly automatic rotation. Key policies grant decrypt only to that service's Pod Identity role. **In transit**: TLS 1.2+ at the edge, mesh mTLS inside, TLS to RDS (`rds.force_ssl=1`), Redis, OpenSearch and MSK.
- **Secrets**: AWS Secrets Manager with rotation (RDS via managed rotation; PSP keys rotated manually each quarter) and External Secrets Operator. No secrets in images, Helm values or env files committed to git (gitleaks in CI, the existing `.claude` hook blocks `.env` edits).
- **Residency**: SCP denies all regions except ap-south-1/ap-south-2 (and us-east-1 only for CloudFront/ACM/WAF global resources).

## 4. AI-specific security

| Threat | Control |
|---|---|
| Prompt injection via uploaded documents / KB / tool results | Tool results and retrieved chunks are wrapped as untrusted data (existing harness). The KB is curated: only Ops/Admin can add sources, and customer-uploaded claim docs never enter `kb-chunks`. Write tools always need user confirmation, so injected instructions can't silently act. |
| Cross-tenant leakage | Retrieval filters are built server-side from the principal, never from model input. Claim-doc index has OpenSearch DLS. Tools call APIs with the user's token, so the APIs enforce ownership. |
| PII/PHI over-exposure to the model | Redaction in `guardrails.py`. Minimal fields per tool, no KYC docs to the model, Bedrock invocation-body logging disabled. |
| Card data to LLM | Never passed (CLAUDE.md rule). The input guardrail scrubs PAN-like numbers from user messages before the model sees them and tells the user not to share card numbers. |
| Cost abuse / DoS | per-user daily token budget, 20 msg/min at the gateway, step cap 8, max_tokens cap |
| Hallucinated coverage | grounding + citations + groundedness check + escalation ([03 §1](03-ai-rag-and-agents.md)) |
| Model refusal / outage | client-side fallback middleware. The portal works without the agent (degradable). |

## 5. Compliance mapping

| Requirement | Where addressed |
|---|---|
| **IRDAI** Information & Cyber Security Guidelines 2023: data localisation, CISO, VAPT, 6-hour CERT-In incident reporting, log retention ≥ 180 d in India | region SCP; CloudTrail/logs retained 400 d+; GuardDuty/SecHub → incident runbook with CERT-In reporting step; annual VAPT + quarterly ASV |
| IRDAI Protection of Policyholders' Interests regs: claim TAT, free-look, grievance | `claims.sla_due_at` + alerts; cancellation refund rules; escalation to grievance queue |
| **DPDP Act 2023 / GDPR**: consent, purpose limitation, access/erasure, breach notice | `consents` ledger; data-export/erasure endpoints with Kafka fan-out; data minimisation; DPIA covers the AI assistant |
| PCI-DSS | SAQ-A through PSP hosted checkout; no PAN in scope |
| UIDAI Aadhaar regs | no Aadhaar number storage; licensed KYC provider |
| RBI e-mandate | mandates via PSP with pre-debit notification (notification-service) |
| Audit trail | `audit.events.v1` → Object Lock S3 + audit DB; agent runs/tool calls/confirmations (existing) |

## 6. Secure SDLC

- **Pre-commit / local**: ruff, gitleaks, the existing Claude Code hooks, `/security-scan` skill.
- **CI gates** (see [06](06-cicd-observability.md)): Snyk Open Source + Code (SAST) + Container + IaC; Trivy image scan; checkov on Terraform; oasdiff for contract breaks; agent red-team evals before release. Any open high/critical fails the build, with exceptions only via `.snyk` with expiry and justification.
- **Supply chain**: pinned base images (distroless/python slim), SBOM (syft) per image, cosign keyless signatures, Kyverno `verifyImages` admission, ECR immutable tags + scan on push, Dependabot.
- **Runtime**: GuardDuty EKS runtime monitoring, Kyverno baseline/restricted policies, read-only root FS, no privileged pods, IMDSv2 hop limit 1.
- **People/process**: `security-reviewer` subagent on every change to services/harness/deploy, 2-person review for `infra/` and `deploy/`, break-glass IAM role with alerting.
