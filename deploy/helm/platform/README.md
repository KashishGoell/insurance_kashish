# EKS platform add-ons

Cluster-level components every InsureCo cluster needs before the `insureco` umbrella chart is installed.
Decisions: [`docs/aws/00-decisions.md`](../../../docs/aws/00-decisions.md) (D10–D19).

| Layer | Component | How | Version |
|---|---|---|---|
| Networking | VPC CNI (`enableNetworkPolicy=true`), CoreDNS, kube-proxy, EKS Pod Identity agent, EBS CSI | EKS add-ons (Terraform) | EKS-managed |
| Nodes | Karpenter + `NodePool`s (`on-demand`, opt-in `spot`) + `EC2NodeClass` (Bottlerocket, IMDSv2 hop 1) | `helmfile.yaml` + `manifests/10-karpenter.yaml` | 1.1.0 |
| Load balancing | AWS Load Balancer Controller — only binds Envoy pods to the Terraform-owned ALB target group | helmfile + `manifests/20-gateway.yaml` (`TargetGroupBinding`) | 1.10.0 |
| Mesh | Istio **ambient** (base, istiod, cni, ztunnel) — mTLS + L4 identity policy | helmfile | 1.24.0 |
| Certificates | cert-manager + AWS Private CA issuer (ALB → Envoy re-encryption cert) | helmfile + `manifests/20-gateway.yaml` | v1.16.1 / PIN-AT-INSTALL |
| API gateway | Envoy Gateway: `GatewayClass`, `EnvoyProxy`, `Gateway` (HTTPS :443), `ClientTrafficPolicy`, `BackendTrafficPolicy` (rate limits). Per-route JWT `SecurityPolicy` comes from each service's chart. | helmfile + `manifests/20-gateway.yaml` | v1.2.0 |
| Secrets | External Secrets Operator + `ClusterSecretStore aws-secrets-manager` | helmfile + `manifests/30-secret-store.yaml` | 0.10.0 |
| Policy | Kyverno: cosign keyless signature verification for ECR images, ECR-only images, no privileged, requests/limits required, non-root + read-only rootfs | helmfile + `manifests/40-kyverno-policies.yaml` | 3.3.0 |
| Autoscaling | KEDA (Kafka-lag scaling for consumers, MSK IAM via Pod Identity) | helmfile | 2.16.0 |
| Tracing / OTLP | ADOT operator (EKS add-on) + `OpenTelemetryCollector adot` → X-Ray, CloudWatch EMF | `manifests/50-observability.yaml` | EKS-managed |
| Metrics | kube-prometheus-stack (Prometheus only) → remote-write to Amazon Managed Prometheus; dashboards in Amazon Managed Grafana | helmfile | PIN-AT-INSTALL |
| Logs | aws-for-fluent-bit → CloudWatch Logs `/insureco/<env>/application` (stream per pod) | helmfile | PIN-AT-INSTALL |

**Versions** are a known-good baseline, not "latest". Before the first install bump each to the newest patch that supports the cluster's Kubernetes version, then pin it in `helmfile.yaml`. Fields marked **VERIFY** in the manifests depend on the exact version (Envoy Gateway `envoyService.name`, Redis TLS for the rate-limit backend).

## Install order

```bash
export ENV=dev
# 1. Terraform has created the cluster, ALB + target group, Pod Identity associations, AMP workspace, PCA.
# 2. Namespaces first (ambient labels must exist before workloads start).
kubectl apply -f manifests/00-namespaces.yaml
# 3. Add-ons.
helmfile -e $ENV apply
# 4. Cluster resources that need env facts (values from `terraform output`):
export CLUSTER_NAME=insureco-$ENV KARPENTER_NODE_ROLE=insureco-$ENV-karpenter-node \
       APP_HOSTNAME=dev.insureco.example.com ALB_TARGET_GROUP_ARN=... ALB_SECURITY_GROUP_ID=sg-... PCA_ARN=... \
       ECR_REGISTRY=<shared-account>.dkr.ecr.ap-south-1.amazonaws.com GITHUB_REPOSITORY=<owner>/<repo>
for f in manifests/*.yaml; do envsubst < "$f" | kubectl apply -f -; done
# 5. Application: deploy/helm/insureco via .github/workflows/deploy-eks.yml
```

`manifests/20-gateway.yaml` contains the `agent-ratelimit` policy in namespace `insureco`. It targets the `agent-service` HTTPRoute and takes effect once that route exists.

## Pod Identity associations Terraform must create

| Namespace / ServiceAccount | Purpose |
|---|---|
| `karpenter/karpenter` | Karpenter controller |
| `kube-system/aws-load-balancer-controller` | target group registration |
| `external-secrets/external-secrets` | `secretsmanager:GetSecretValue` on `insureco/<env>/*` + KMS decrypt |
| `kyverno/kyverno-admission-controller` | `ecr:GetAuthorizationToken`, `ecr:BatchGetImage` (signature lookup) |
| `keda/keda-operator` | `sts:AssumeRole` into workload roles (`identityOwner: workload`) |
| `observability/amp-ingest` | `aps:RemoteWrite` |
| `observability/adot-collector` | X-Ray + CloudWatch |
| `observability/fluent-bit` | CloudWatch Logs |
| `cert-manager/aws-privateca-issuer` | `acm-pca:IssueCertificate`, `GetCertificate` |
| `insureco/<service-name>` (e.g. `insureco/claims-service`) | per-service least privilege (see umbrella `values.yaml` header for which AWS APIs each service uses) |

## Rate limits (initial numbers, tune from real traffic)

| Where | Key | Limit |
|---|---|---|
| WAF (edge, Terraform) | client IP | coarse flood protection |
| Envoy `insureco-ratelimit` | client IP (XFF, 2 trusted hops) | 600 req/min |
| Envoy `insureco-ratelimit` | `x-user-sub` (from Cognito JWT) | 300 req/min |
| Envoy `agent-ratelimit` | `x-user-sub` on `/api/agent` | 20 req/min |
