# Observability (D19): Amazon Managed Prometheus + Managed Grafana, KMS-encrypted CloudWatch log
# groups for application / audit / security streams, SNS alarm topic, baseline alarms.
# In-cluster collection (ADOT collector → AMP remote-write, X-Ray, CloudWatch; Fluent Bit) is
# deployed by deploy/helm/platform with the Pod Identity role output here.

variable "name" { type = string }
variable "logs_kms_key_arn" { type = string }
variable "app_log_retention_days" {
  type    = number
  default = 90
}
variable "audit_log_retention_days" {
  type    = number
  default = 400 # hot; long-term copy lands in S3 audit-archive (Object Lock)
}
variable "alarm_emails" {
  type    = list(string)
  default = []
}
variable "rds_instance_id" { type = string }
variable "opensearch_domain_name" { type = string }
variable "msk_cluster_name" { type = string }
variable "grafana_admin_group_ids" {
  type        = list(string)
  description = "IAM Identity Center group IDs mapped to Grafana Admin"
  default     = []
}
variable "tags" {
  type    = map(string)
  default = {}
}

data "aws_caller_identity" "current" {}

# ---------------- Logs ----------------
locals {
  log_groups = {
    application = var.app_log_retention_days
    audit       = var.audit_log_retention_days
    security    = var.audit_log_retention_days
    agent        = var.app_log_retention_days
    otel-metrics = 30 # ADOT EMF metrics (deploy/helm/platform/manifests/50-observability.yaml)
  }
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = local.log_groups
  # /insureco/<env>/<group> — the same names deploy/helm/platform (logGroupPrefix) writes to
  name              = "/insureco/${trimprefix(var.name, "insureco-")}/${each.key}"
  retention_in_days = each.value
  kms_key_id        = var.logs_kms_key_arn
  tags              = var.tags
}

# ---------------- Metrics + dashboards ----------------
resource "aws_prometheus_workspace" "this" {
  alias       = var.name
  kms_key_arn = var.logs_kms_key_arn
  tags        = var.tags
}

resource "aws_iam_role" "grafana" {
  name = "${var.name}-grafana"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "grafana.amazonaws.com" }
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "grafana" {
  for_each = toset([
    "arn:aws:iam::aws:policy/AmazonPrometheusQueryAccess",
    "arn:aws:iam::aws:policy/CloudWatchReadOnlyAccess",
    "arn:aws:iam::aws:policy/AWSXrayReadOnlyAccess",
  ])
  role       = aws_iam_role.grafana.name
  policy_arn = each.value
}

resource "aws_grafana_workspace" "this" {
  name                     = var.name
  account_access_type      = "CURRENT_ACCOUNT"
  authentication_providers = ["AWS_SSO"]
  permission_type          = "CUSTOMER_MANAGED"
  role_arn                 = aws_iam_role.grafana.arn
  data_sources             = ["PROMETHEUS", "CLOUDWATCH", "XRAY"]
  tags                     = var.tags
}

resource "aws_grafana_role_association" "admins" {
  count        = length(var.grafana_admin_group_ids) > 0 ? 1 : 0
  role         = "ADMIN"
  group_ids    = var.grafana_admin_group_ids
  workspace_id = aws_grafana_workspace.this.id
}

# Pod Identity policy for the ADOT collector / Fluent Bit (consumed by the eks module)
data "aws_iam_policy_document" "collector" {
  statement {
    actions   = ["aps:RemoteWrite"]
    resources = [aws_prometheus_workspace.this.arn]
  }
  statement {
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
    resources = ["*"]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = [for g in aws_cloudwatch_log_group.this : "${g.arn}:*"]
  }
}

# ---------------- Alarms ----------------
resource "aws_sns_topic" "alarms" {
  name              = "${var.name}-alarms"
  kms_master_key_id = var.logs_kms_key_arn # CMK: CloudWatch alarms cannot publish to topics using alias/aws/sns
  tags              = var.tags
}

resource "aws_sns_topic_subscription" "email" {
  for_each  = toset(var.alarm_emails)
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = each.value
}

locals {
  alarms = {
    rds-cpu = {
      namespace = "AWS/RDS", metric = "CPUUtilization", stat = "Average", threshold = 80, op = "GreaterThanThreshold"
      dims      = { DBInstanceIdentifier = var.rds_instance_id }
    }
    rds-free-storage = {
      namespace = "AWS/RDS", metric = "FreeStorageSpace", stat = "Minimum", threshold = 20 * 1024 * 1024 * 1024, op = "LessThanThreshold"
      dims      = { DBInstanceIdentifier = var.rds_instance_id }
    }
    opensearch-red = {
      namespace = "AWS/ES", metric = "ClusterStatus.red", stat = "Maximum", threshold = 0, op = "GreaterThanThreshold"
      dims      = { DomainName = var.opensearch_domain_name, ClientId = data.aws_caller_identity.current.account_id }
    }
    opensearch-jvm = {
      namespace = "AWS/ES", metric = "JVMMemoryPressure", stat = "Maximum", threshold = 85, op = "GreaterThanThreshold"
      dims      = { DomainName = var.opensearch_domain_name, ClientId = data.aws_caller_identity.current.account_id }
    }
    msk-offline-partitions = {
      namespace = "AWS/Kafka", metric = "OfflinePartitionsCount", stat = "Maximum", threshold = 0, op = "GreaterThanThreshold"
      dims      = { "Cluster Name" = var.msk_cluster_name }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "${var.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  statistic           = each.value.stat
  threshold           = each.value.threshold
  comparison_operator = each.value.op
  dimensions          = each.value.dims
  period              = 300
  evaluation_periods  = 2
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
  tags                = var.tags
}

output "prometheus_workspace_arn" { value = aws_prometheus_workspace.this.arn }
output "prometheus_remote_write_url" { value = "${aws_prometheus_workspace.this.prometheus_endpoint}api/v1/remote_write" }
output "grafana_endpoint" { value = aws_grafana_workspace.this.endpoint }
output "alarm_topic_arn" { value = aws_sns_topic.alarms.arn }
output "log_group_names" {
  value = { for k, v in aws_cloudwatch_log_group.this : k => v.name }
}
output "collector_policy_json" { value = data.aws_iam_policy_document.collector.json }
