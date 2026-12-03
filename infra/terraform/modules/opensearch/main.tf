# Amazon OpenSearch Service managed domain (D5): VPC-only, 3 AZ, dedicated masters in prod,
# fine-grained access control (IAM master role), node-to-node + at-rest encryption, TLS 1.2+.
# k-NN (faiss HNSW) is built in; index mappings + hybrid search pipeline are created by the
# knowledge-service bootstrap Job (see docs/aws), not by Terraform.

variable "name" { type = string }
variable "vpc_id" { type = string }
variable "subnet_ids" {
  type        = list(string)
  description = "One subnet per AZ (count must equal zone count)"
}
variable "client_security_group_ids" { type = list(string) }
variable "kms_key_arn" { type = string }
variable "logs_kms_key_arn" { type = string }
variable "engine_version" {
  type    = string
  default = "OpenSearch_2.17"
}
variable "instance_type" { type = string }
variable "instance_count" { type = number }
variable "dedicated_master" {
  type = object({ enabled = bool, type = string })
}
variable "ebs_volume_gb" { type = number }
variable "master_role_arn" {
  type        = string
  description = "IAM role mapped to the FGAC all_access role (break-glass / bootstrap Job)"
}
variable "client_role_arns" {
  type        = list(string)
  description = "Pod Identity roles allowed es:ESHttp* (knowledge-service, agent-service)"
}
variable "tags" {
  type    = map(string)
  default = {}
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  zone_count = length(var.subnet_ids)
  domain_arn = "arn:aws:es:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:domain/${var.name}"
}

resource "aws_security_group" "this" {
  name        = "${var.name}-opensearch"
  description = "OpenSearch HTTPS from EKS"
  vpc_id      = var.vpc_id
  tags        = var.tags
}

resource "aws_vpc_security_group_ingress_rule" "clients" {
  for_each                     = toset(var.client_security_group_ids)
  security_group_id            = aws_security_group.this.id
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = toset(["index-slow", "search-slow", "es-application", "audit"])
  name              = "/aws/opensearch/${var.name}/${each.value}"
  retention_in_days = 90
  kms_key_id        = var.logs_kms_key_arn
  tags              = var.tags
}

data "aws_iam_policy_document" "logs" {
  statement {
    actions   = ["logs:PutLogEvents", "logs:CreateLogStream"]
    resources = [for g in aws_cloudwatch_log_group.this : "${g.arn}:*"]
    principals {
      type        = "Service"
      identifiers = ["es.amazonaws.com"]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "this" {
  policy_name     = "${var.name}-opensearch"
  policy_document = data.aws_iam_policy_document.logs.json
}

data "aws_iam_policy_document" "access" {
  statement {
    actions   = ["es:ESHttp*"]
    resources = ["${local.domain_arn}/*"]
    principals {
      type        = "AWS"
      identifiers = concat([var.master_role_arn], var.client_role_arns)
    }
  }
}

resource "aws_opensearch_domain" "this" {
  domain_name    = var.name
  engine_version = var.engine_version

  cluster_config {
    instance_type          = var.instance_type
    instance_count         = var.instance_count
    zone_awareness_enabled = local.zone_count > 1
    dynamic "zone_awareness_config" {
      for_each = local.zone_count > 1 ? [1] : []
      content {
        availability_zone_count = local.zone_count
      }
    }
    dedicated_master_enabled = var.dedicated_master.enabled
    dedicated_master_type    = var.dedicated_master.enabled ? var.dedicated_master.type : null
    dedicated_master_count   = var.dedicated_master.enabled ? 3 : null
  }

  vpc_options {
    subnet_ids         = var.subnet_ids
    security_group_ids = [aws_security_group.this.id]
  }

  ebs_options {
    ebs_enabled = true
    volume_type = "gp3"
    volume_size = var.ebs_volume_gb
  }

  encrypt_at_rest {
    enabled    = true
    kms_key_id = var.kms_key_arn
  }

  node_to_node_encryption {
    enabled = true
  }

  domain_endpoint_options {
    enforce_https       = true
    tls_security_policy = "Policy-Min-TLS-1-2-PFS-2023-10"
  }

  advanced_security_options {
    enabled                        = true
    anonymous_auth_enabled         = false
    internal_user_database_enabled = false
    master_user_options {
      master_user_arn = var.master_role_arn
    }
  }

  advanced_options = {
    "rest.action.multi.allow_explicit_index" = "false"
  }

  dynamic "log_publishing_options" {
    for_each = {
      INDEX_SLOW_LOGS     = "index-slow"
      SEARCH_SLOW_LOGS    = "search-slow"
      ES_APPLICATION_LOGS = "es-application"
      AUDIT_LOGS          = "audit"
    }
    content {
      log_type                 = log_publishing_options.key
      cloudwatch_log_group_arn = aws_cloudwatch_log_group.this[log_publishing_options.value].arn
    }
  }

  access_policies = data.aws_iam_policy_document.access.json
  tags            = var.tags
  depends_on      = [aws_cloudwatch_log_resource_policy.this]
}

output "endpoint" { value = aws_opensearch_domain.this.endpoint }
output "domain_arn" { value = aws_opensearch_domain.this.arn }
