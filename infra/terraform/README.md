# InsureCo — Terraform (AWS target)

Implements [`docs/aws/00-decisions.md`](../../docs/aws/00-decisions.md). Region **ap-south-1**; one AWS account per env + `shared` (ECR) + `security` (org log archive, delegated security admin — managed by the landing-zone repo, not here).

## Layout

```
infra/terraform/
├── bootstrap/            # per-account state bucket + KMS (local state, run once)
├── modules/
│   ├── network/          # VPC 3 AZ: public / private-app / private-data, NAT, NACLs, VPC endpoints, flow logs
│   ├── kms/              # one CMK per data class: rds, s3-docs, opensearch, msk, logs, secrets, eks, ecr, elasticache
│   ├── eks/              # EKS 1.31, system node group, managed add-ons, Karpenter IAM + SQS, Pod Identity roles
│   ├── rds/              # Postgres 16 Multi-AZ, forced TLS, IAM auth, pgaudit, PI, RDS Proxy
│   ├── elasticache/      # Valkey 7 cluster mode, TLS, AUTH token in Secrets Manager
│   ├── opensearch/       # VPC domain, FGAC (IAM master), k-NN, slow/audit logs
│   ├── msk/              # Kafka 3.7, IAM auth, TLS, no auto topic creation, RF 3 / min ISR 2
│   ├── s3/               # documents, knowledge-base, audit-archive (Object Lock 7y), logs
│   ├── cognito/          # user pool, 6 role groups, ABAC custom attrs, web+mobile PKCE clients, M2M scopes
│   ├── edge/             # ACM (us-east-1), CloudFront (SPA via OAC + /api/* → ALB), WAF, Route 53
│   ├── bedrock/          # least-privilege invoke policies (Claude Opus 5.5 / Haiku 5.5, Titan v2), invocation logging
│   ├── observability/    # AMP, AMG, KMS log groups (application/audit/security/agent), SNS, baseline alarms
│   ├── security-baseline/# GuardDuty (+EKS runtime), Security Hub (FSBP, CIS 3.0), Inspector, Config, CloudTrail, Access Analyzer, Macie
│   ├── ecr/              # repos per service, immutable tags, scan on push, KMS, cross-account pull
│   └── github-oidc/      # GitHub OIDC provider + roles scoped by `sub` (environment / ref)
├── stack/                # composes all modules for ONE environment (env roots only pass sizes)
└── envs/
    ├── shared/           # ECR + ci-push role
    ├── dev/ staging/ prod/   # backend.tf, versions.tf, variables.tf, main.tf, outputs.tf, terraform.tfvars
```

Environment sizing (from `terraform.tfvars`):

| | dev | staging | prod |
|---|---|---|---|
| VPC CIDR | 10.20.0.0/16 | 10.30.0.0/16 | 10.40.0.0/16 |
| NAT | 1 | 3 | 3 |
| RDS | db.t4g.medium, single-AZ | db.r7g.large, Multi-AZ | db.r7g.xlarge, Multi-AZ |
| Valkey | t4g.small, 1 shard, 0 replicas | r7g.large, 1×1 | r7g.large, 2 shards × 2 replicas |
| OpenSearch | 1 × r7g.large, 1 AZ | 3 × r7g.large, 3 AZ | 3 × r7g.xlarge + 3 m7g.large masters |
| MSK | 3 × kafka.t3.small | 3 × kafka.m7g.large | 3 × kafka.m7g.large, 500 GB |
| System nodes | 2 (m7g.large) | 3 | 3–6 |
| EKS API | private + office CIDR | private + office CIDR | **private only** |
| Bedrock prompt logging | on (synthetic data) | off | off |

Subnet plan per /16: public `/20` ×3 (`.0`, `.16`, `.32`), data `/22` ×3 (`.48`, `.52`, `.56`), app `/18` ×3 (`.64`, `.128`, `.192`) — pods take VPC IPs, so the app tier gets most of the space.

## Bootstrap & apply order

```powershell
# 0. once per account (dev, staging, prod, shared), local state
cd infra/terraform/bootstrap; terraform init; terraform apply -var account_label=dev

# 1. shared account: ECR + CI push role
cd ../envs/shared; terraform init; terraform apply

# 2. env account — phase 1 (no ALB yet → CloudFront serves the SPA only)
cd ../dev; terraform init; terraform plan -out tf.plan; terraform apply tf.plan

# 3. deploy the platform chart (deploy/helm/platform): Karpenter, AWS LB Controller, Envoy Gateway,
#    Istio ambient, External Secrets, ADOT, Kyverno, db-bootstrap + topic Jobs → creates the ALB

# 4. phase 2: set alb_origin_domain in terraform.tfvars, apply again → CloudFront gets /api/* → ALB
```

Manual, once per account (not Terraform resources): **Bedrock model access** for Claude Opus 5.5, Claude Haiku 5.5 and Titan Text Embeddings V2; SES production access + verified domain; SMS sender ID / DLT registration (India) for SNS.

## Not managed here

- Everything inside the cluster: Helm charts in `deploy/helm/` (platform add-ons, apps). Terraform outputs (`terraform output -json platform`) feed their values.
- Per-service **databases and login roles** (`<svc>_db` / `<svc>_svc`): created by the `db-bootstrap` Job using the master secret; passwords come from the `insureco-<env>/db/<svc>` secrets created here. Terraform has no network path to the data tier by design.
- **OpenSearch index templates + hybrid search pipeline** and **Kafka topics**: bootstrap Jobs in the platform chart.
- Org-level controls (SCPs incl. region pinning to ap-south-1/ap-south-2, org CloudTrail, delegated admins, IAM Identity Center): landing-zone repo.
- DR region (ap-south-2) warm standby: roadmap phase 5 — RDS cross-region read replica, S3 CRR, OpenSearch snapshot copy, MSK Replicator.

## Security scanning

```powershell
snyk iac test infra/terraform --severity-threshold=high     # also runs in CI (docs/07-cicd-security.md)
checkov -d infra/terraform --framework terraform --quiet
terraform fmt -check -recursive infra/terraform
```

Accepted findings go in `.snyk` / `# checkov:skip=<ID>: <reason>` next to the resource, with a reason — never blanket-disable a check.

## Known gaps / verify before first apply

- `terraform validate` has **not** been run (no Terraform binary in the authoring environment); run `terraform init -backend=false && terraform validate` in each env first.
- `bedrock-mantle` VPC endpoint service name and the Mantle IAM actions (`modules/bedrock` `mantle_actions`, empty by default) — confirm against AWS docs for ap-south-1.
- Claude Opus 5.5 / Haiku 5.5 availability in ap-south-1. If only a cross-region inference profile exists, add its ARN to `bedrock_extra_model_arns` **after** compliance sign-off (inference may leave India).
- AWS Load Balancer Controller IAM policy: pin the upstream `iam_policy.json` for the chosen controller version and add it to `workload_policies` (`kube-system/aws-load-balancer-controller`).
- Karpenter `EC2NodeClass` must select the EKS cluster security group (`aws:eks:cluster-name` tag) — the data-tier SGs only admit that SG.
- The CloudFront → ALB origin secret lives in Terraform state (state is KMS-encrypted and access-restricted); rotate by tainting `random_password.origin_verify`.
