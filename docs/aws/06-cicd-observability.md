# 06 — DevSecOps pipeline & observability

## 1. CI/CD pipeline

```mermaid
flowchart LR
  DEV[Developer + Claude Code<br/>hooks: ruff · secret guard] -->|PR| GH[GitHub]
  subgraph CI["ci.yml (every PR / push)"]
    L[ruff · tsc] --> T[pytest per service<br/>matrix]
    T --> EV[agent offline evals]
    L --> FE[frontend build]
    T --> CT[contract checks<br/>oasdiff · event schema compat]
    L --> SEC[Snyk OSS · Code · IaC<br/>gitleaks]
  end
  subgraph BUILD["build-push.yml (main, tags)"]
    B1[OIDC → AWS role] --> B2[buildx arm64+amd64]
    B2 --> B3[Trivy: fail on CRITICAL<br/>Snyk Container]
    B3 --> B4[SBOM syft] --> B5[cosign keyless sign] --> B6[(ECR immutable<br/>tag = git sha)]
  end
  subgraph CD["deploy-eks.yml"]
    D1[dev: auto on main] --> D2[smoke + e2e]
    D2 --> D3[staging: auto after dev<br/>+ live evals + k6 smoke]
    D3 --> D4{prod: tag v*<br/>GitHub env approval}
    D4 --> D5[helm upgrade --atomic --wait<br/>umbrella chart]
    D5 --> D6[post-deploy smoke /health via gateway]
    D6 -- fail --> RB[auto-rollback --atomic<br/>or manual helm rollback job]
  end
  subgraph IAC["infra.yml (infra/terraform/**)"]
    I1[fmt · validate · checkov · Snyk IaC] --> I2[plan → PR comment]
    I2 --> I3[apply dev on main] --> I4[apply staging/prod on approval]
  end
  GH --> CI --> BUILD --> CD
  GH --> IAC
  B6 -. Kyverno verifyImages .-> D5
```

| Stage | Tooling | Gate |
|---|---|---|
| Source control | GitHub, protected `main`, CODEOWNERS (`infra/`, `deploy/`, `services/payment_service`, `agent_service/harness` need security owner) | 1–2 approvals, signed commits |
| Build | Docker multi-stage, distroless/slim Python, non-root | reproducible, pinned digests |
| SAST | Snyk Code | no high/critical |
| Dependency scan | Snyk Open Source (Python + npm), Dependabot | no high/critical with fix |
| Vulnerability scan | Trivy + Snyk Container on images; Inspector on ECR continuously | no CRITICAL |
| IaC scan | Snyk IaC + checkov on Terraform and Helm templates | no high |
| Secrets | gitleaks; AWS Secrets Manager at runtime; GitHub OIDC (no AWS keys in GitHub) | 0 findings |
| Contract | oasdiff (OpenAPI), Glue schema compatibility (events), `contract-checker` subagent | no breaking change without `/v2` |
| AI | offline evals (CI), live grounded-answer + red-team evals (staging) | thresholds in [03 §3.4](03-ai-rag-and-agents.md#34-evals-extend-servicesagent_serviceevals) |
| Deploy | Helm 3 umbrella chart `deploy/helm/insureco`, per-env values; DB migrations as Helm pre-upgrade Job (expand → migrate → contract) | `--atomic` rollback; one-release DB-compatible |
| Progressive delivery (phase 4) | Argo Rollouts canary 10% → 50% → 100% with AMP analysis (5xx, p95) | auto-abort |

Release flow: see the `release` skill. Production deploys only from signed tags `vX.Y.Z`, with the change record auto-generated from PR titles.

## 2. Observability

```mermaid
flowchart LR
  subgraph Pods
    S[FastAPI services<br/>OTel SDK auto-instrumentation<br/>FastAPI · httpx · SQLAlchemy · aiokafka · botocore]
    AG[agent-service<br/>+ GenAI spans: model, tokens, cache hits, tools]
  end
  S & AG -->|OTLP| ADOT[ADOT Collector<br/>DaemonSet + gateway]
  ADOT -->|traces| XR[AWS X-Ray]
  ADOT -->|metrics| AMP[(Amazon Managed Prometheus)]
  KSM[kube-state-metrics · node-exporter · Envoy · Istio] --> AMP
  S & AG -->|JSON stdout| FB[Fluent Bit] --> CWL[(CloudWatch Logs<br/>app · audit · security)]
  CWL -->|subscription| SL[Security account / SIEM]
  AMP --> AMG[Amazon Managed Grafana]
  XR & CWL --> AMG
  AMP & CWL --> AL[Alarms → SNS → PagerDuty/Slack]
```

### Signals

| Signal | What | Where |
|---|---|---|
| Logs | JSON: `ts, level, service, rid, trace_id, span_id, route, status, latency_ms, actor_id (uuid), event`. **No PII/PAN.** Scrubber filter in `insurance_common.logging` + Fluent Bit Lua redaction as a backstop. | CloudWatch Logs: `/insureco/<env>/application` (log stream per pod; 30–90 d hot, then S3), `/insureco/<env>/audit` (400 d), `/insureco/<env>/security` (400 d) |
| Metrics | RED per route (`http_server_duration`), Kafka consumer lag, outbox backlog, DB pool, cache hit ratio, business KPIs (quotes/min, conversion, claims by status, payment success rate), **agent**: runs, steps/run, tokens in/out, cache read ratio, refusals, fallback rate, tool errors, confirm rate, escalations, groundedness failures, retrieval confidence distribution | AMP → Grafana |
| Traces | end-to-end from gateway through services, Kafka (context in headers), Bedrock calls | X-Ray (sampling 5% + 100% of errors / slow) |
| Cluster | node/pod CPU-mem, Karpenter provisioning, HPA/KEDA decisions, Istio golden signals | AMP (Prometheus agent remote-write) |

### Dashboards (Grafana)
1. **Platform overview**: SLOs per service, error budget burn.
2. **Business**: policies sold, premium (₹), claims funnel & TAT vs IRDAI SLA, payment success by method (UPI/card/net-banking).
3. **AI assistant**: cost per conversation, tokens, cache hit ratio, refusals/fallbacks, escalations, thumbs-down rate, retrieval confidence.
4. **Kafka & data**: consumer lag, DLQ depth, outbox age, RDS/OpenSearch/Redis health.
5. **Security**: WAF blocks, auth failures, 401/404 spikes per actor, GuardDuty findings.

### SLOs and alerts

| SLO | Target | Alert (multi-window burn rate) |
|---|---|---|
| Availability quote/policy/payment/claims API | 99.9% | 2% budget in 1 h or 5% in 6 h |
| Latency CRUD p95 | < 300 ms | p95 > 300 ms for 10 min |
| Agent first token p95 | < 4 s (stream); full reply p95 < 15 s | 15 min breach |
| Payment webhook → policy active | p99 < 60 s | outbox age > 120 s |
| Claim decision TAT | per IRDAI rules (e.g. 30 d after last doc) | task due in < 48 h |
| Kafka consumer lag | < 1,000 msgs | > 10k for 10 min |
| Others | 5xx > 2% (5 min), pod restarts, DLQ > 0, agent refusal/fallback spike, token spend > daily budget, GuardDuty high finding | |

The runbook extends [`../08-production.md`](../08-production.md#runbook) with Kafka/DLQ replay, OpenSearch re-index, Bedrock throttling (raise quota, lower effort, fall back to mock/degraded mode), and region failover.
