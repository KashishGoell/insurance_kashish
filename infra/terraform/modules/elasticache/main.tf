# ElastiCache Valkey (Redis OSS 7-compatible) in cluster mode (D7): TLS in transit, KMS at rest,
# AUTH token from Secrets Manager. Sessions, rate-limit counters (Envoy global rate limit), read-through cache.

variable "name" { type = string }
variable "vpc_id" { type = string }
variable "subnet_ids" { type = list(string) }
variable "client_security_group_ids" { type = list(string) }
variable "kms_key_arn" { type = string }
variable "secrets_kms_key_arn" { type = string }
variable "node_type" { type = string }
variable "num_shards" { type = number }
variable "replicas_per_shard" { type = number }
variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_elasticache_subnet_group" "this" {
  name       = var.name
  subnet_ids = var.subnet_ids
  tags       = var.tags
}

resource "aws_security_group" "this" {
  name        = "${var.name}-cache"
  description = "Valkey from EKS"
  vpc_id      = var.vpc_id
  tags        = var.tags
}

resource "aws_vpc_security_group_ingress_rule" "clients" {
  for_each                     = toset(var.client_security_group_ids)
  security_group_id            = aws_security_group.this.id
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}

resource "random_password" "auth" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "auth" {
  name       = "${var.name}/cache/auth-token"
  kms_key_id = var.secrets_kms_key_arn
  tags       = var.tags
}

resource "aws_secretsmanager_secret_version" "auth" {
  secret_id     = aws_secretsmanager_secret.auth.id
  secret_string = random_password.auth.result
}

resource "aws_elasticache_parameter_group" "this" {
  name   = "${var.name}-valkey7"
  family = "valkey7"
  parameter {
    name  = "cluster-enabled"
    value = "yes"
  }
  tags = var.tags
}

resource "aws_elasticache_replication_group" "this" {
  replication_group_id = var.name
  description          = "${var.name} sessions, rate limits, cache"
  engine               = "valkey"
  engine_version       = "7.2"
  node_type            = var.node_type
  port                 = 6379
  parameter_group_name = aws_elasticache_parameter_group.this.name

  num_node_groups         = var.num_shards
  replicas_per_node_group = var.replicas_per_shard

  automatic_failover_enabled = var.replicas_per_shard > 0
  multi_az_enabled           = var.replicas_per_shard > 0

  subnet_group_name  = aws_elasticache_subnet_group.this.name
  security_group_ids = [aws_security_group.this.id]

  at_rest_encryption_enabled = true
  kms_key_id                 = var.kms_key_arn
  transit_encryption_enabled = true
  transit_encryption_mode    = "required"
  auth_token                 = random_password.auth.result
  auth_token_update_strategy = "ROTATE"

  snapshot_retention_limit   = 3
  snapshot_window            = "19:30-20:30"
  maintenance_window         = "sun:21:00-sun:22:00"
  auto_minor_version_upgrade = true
  apply_immediately          = false

  tags = var.tags
}

output "configuration_endpoint" { value = aws_elasticache_replication_group.this.configuration_endpoint_address }
output "auth_secret_arn" { value = aws_secretsmanager_secret.auth.arn }
