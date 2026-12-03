# Values the platform Helm chart (deploy/helm/platform) and app charts need.
output "vpc_id" { value = module.network.vpc_id }
output "cluster_name" { value = module.eks.cluster_name }
output "cluster_endpoint" { value = module.eks.cluster_endpoint }
output "karpenter_queue_name" { value = module.eks.karpenter_queue_name }
output "karpenter_node_role" { value = module.eks.node_role_name }
output "pod_role_arns" { value = module.eks.pod_role_arns }

output "rds_proxy_endpoint" { value = module.rds.proxy_endpoint }
output "rds_endpoint" { value = module.rds.endpoint }
output "db_secret_arns" {
  value = { for k, s in aws_secretsmanager_secret.db : k => s.arn }
}
output "cache_endpoint" { value = module.elasticache.configuration_endpoint }
output "cache_auth_secret_arn" { value = module.elasticache.auth_secret_arn }
output "opensearch_endpoint" { value = module.opensearch.endpoint }
output "msk_bootstrap_brokers_iam" { value = module.msk.bootstrap_brokers_iam }
output "buckets" { value = module.s3.bucket_names }

output "cognito_issuer_url" { value = module.cognito.issuer_url }
output "cognito_jwks_url" { value = module.cognito.jwks_url }
output "cognito_web_client_id" { value = module.cognito.web_client_id }
output "cognito_mobile_client_id" { value = module.cognito.mobile_client_id }
output "cognito_m2m_client_ids" { value = module.cognito.m2m_client_ids }

output "cloudfront_distribution_id" { value = module.edge.distribution_id }
output "spa_bucket" { value = module.edge.spa_bucket }
output "origin_verify_secret_arn" { value = module.edge.origin_verify_secret_arn }

output "prometheus_remote_write_url" { value = module.observability.prometheus_remote_write_url }
output "grafana_endpoint" { value = module.observability.grafana_endpoint }
output "ecr_registry" { value = "${var.ecr_account_id}.dkr.ecr.${local.region}.amazonaws.com" }
output "github_deploy_role_arn" { value = module.github_oidc.role_arns["deploy-${var.env}"] }
