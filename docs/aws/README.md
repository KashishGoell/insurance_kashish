# InsureCo on AWS — enterprise target architecture

This is the target state for evolving the current platform (6 FastAPI services, React portal, Claude-powered agent) into an enterprise insurance AI platform on AWS: EKS microservices, event streaming, RAG and agentic AI, Cognito identity, DevSecOps and full observability.

> **Status:** design + IaC + deployment charts. The services in `services/` still implement the **current** contracts in [`../02-architecture.md`](../02-architecture.md). The [roadmap](08-roadmap.md) moves this design into contracts and code phase by phase.

| # | Document | Covers |
|---|---|---|
| 00 | [Decisions](00-decisions.md) | ADR summary, service catalogue, names |
| 01 | [System, AWS & Kubernetes architecture](01-system-architecture.md) | system diagram, AWS deployment, network design, EKS layout, folder structure, technology stack |
| 02 | [Data architecture](02-data-architecture.md) | PostgreSQL schema per service, OpenSearch vector index, Redis keys, Kafka topics, S3 layout |
| 03 | [AI: RAG & agents](03-ai-rag-and-agents.md) | ingestion → chunking → embeddings → hybrid retrieval → grounded generation; agent orchestration, tools, escalation, evals, Bedrock specifics |
| 04 | [API design](04-api-design.md) | conventions + endpoints per service and role |
| 05 | [Security architecture](05-security-architecture.md) | defence in depth, RBAC/ABAC, data protection, AI security, IRDAI/DPDP/GDPR/PCI mapping |
| 06 | [CI/CD & observability](06-cicd-observability.md) | DevSecOps pipeline, gates, telemetry, dashboards, SLOs |
| 07 | [Sequence diagrams](07-sequence-diagrams.md) | buy policy, policy lifecycle, claim processing, cashless pre-auth, AI assistant |
| 08 | [Roadmap](08-roadmap.md) | phased plan, exit criteria, risks |

Implementation artefacts:

| Path | What |
|---|---|
| [`infra/terraform/`](../../infra/terraform/README.md) | AWS infrastructure: modules + `envs/{dev,staging,prod}` |
| [`deploy/helm/`](../../deploy/helm/) | `insureco-service` chart, `insureco` umbrella chart, `platform` add-ons |
| [`.github/workflows/`](../../.github/workflows/) | `ci`, `build-push`, `deploy-eks`, `infra` |

Diagrams are Mermaid and render on GitHub and in most Markdown viewers.
