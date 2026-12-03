# Per-account detective controls. In the AWS Organization the `security` account is the delegated
# administrator for GuardDuty / Security Hub / Macie / Inspector and holds the org CloudTrail; this module
# enables the member-side pieces and an account trail so a standalone env account is never blind.

variable "name" { type = string }
variable "trail_bucket_name" {
  type        = string
  description = "Audit-archive bucket (Object Lock) or the security account's log archive bucket"
}
variable "logs_kms_key_arn" { type = string }
variable "documents_bucket_name" {
  type        = string
  description = "Macie classification job target (claim/policy documents)"
}
variable "enable_macie_job" {
  type    = bool
  default = true
}
variable "tags" {
  type    = map(string)
  default = {}
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_partition" "current" {}

# ---------------- GuardDuty (incl. EKS + runtime + S3 + RDS + malware) ----------------
resource "aws_guardduty_detector" "this" {
  enable                       = true
  finding_publishing_frequency = "FIFTEEN_MINUTES"
  tags                         = var.tags
}

resource "aws_guardduty_detector_feature" "this" {
  for_each    = toset(["S3_DATA_EVENTS", "EKS_AUDIT_LOGS", "RDS_LOGIN_EVENTS", "EBS_MALWARE_PROTECTION", "LAMBDA_NETWORK_LOGS"])
  detector_id = aws_guardduty_detector.this.id
  name        = each.value
  status      = "ENABLED"
}

resource "aws_guardduty_detector_feature" "runtime" {
  detector_id = aws_guardduty_detector.this.id
  name        = "RUNTIME_MONITORING"
  status      = "ENABLED"
  additional_configuration {
    name   = "EKS_ADDON_MANAGEMENT"
    status = "ENABLED"
  }
}

# ---------------- Security Hub: FSBP + CIS ----------------
resource "aws_securityhub_account" "this" {
  enable_default_standards = false
}

resource "aws_securityhub_standards_subscription" "fsbp" {
  standards_arn = "arn:${data.aws_partition.current.partition}:securityhub:${data.aws_region.current.region}::standards/aws-foundational-security-best-practices/v/1.0.0"
  depends_on    = [aws_securityhub_account.this]
}

resource "aws_securityhub_standards_subscription" "cis" {
  standards_arn = "arn:${data.aws_partition.current.partition}:securityhub:${data.aws_region.current.region}::standards/cis-aws-foundations-benchmark/v/3.0.0"
  depends_on    = [aws_securityhub_account.this]
}

# ---------------- Inspector (ECR + EC2 scanning) ----------------
resource "aws_inspector2_enabler" "this" {
  account_ids    = [data.aws_caller_identity.current.account_id]
  resource_types = ["ECR", "EC2"]
}

# ---------------- IAM Access Analyzer ----------------
resource "aws_accessanalyzer_analyzer" "this" {
  analyzer_name = "${var.name}-account"
  type          = "ACCOUNT"
  tags          = var.tags
}

# ---------------- AWS Config ----------------
resource "aws_iam_role" "config" {
  name = "${var.name}-config"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "config.amazonaws.com" }
    }]
  })
  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "config" {
  role       = aws_iam_role.config.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AWS_ConfigRole"
}

resource "aws_iam_role_policy" "config_s3" {
  role = aws_iam_role.config.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:PutObject", "s3:GetBucketAcl"]
      Resource = ["arn:aws:s3:::${var.trail_bucket_name}", "arn:aws:s3:::${var.trail_bucket_name}/config/*"]
    }]
  })
}

resource "aws_config_configuration_recorder" "this" {
  name     = var.name
  role_arn = aws_iam_role.config.arn
  recording_group {
    all_supported                 = true
    include_global_resource_types = true
  }
}

resource "aws_config_delivery_channel" "this" {
  name           = var.name
  s3_bucket_name = var.trail_bucket_name
  s3_key_prefix  = "config"
  depends_on     = [aws_config_configuration_recorder.this]
}

resource "aws_config_configuration_recorder_status" "this" {
  name       = aws_config_configuration_recorder.this.name
  is_enabled = true
  depends_on = [aws_config_delivery_channel.this]
}

# ---------------- CloudTrail (account trail; org trail lives in `security`) ----------------
resource "aws_cloudtrail" "this" {
  name                          = var.name
  s3_bucket_name                = var.trail_bucket_name
  s3_key_prefix                 = "cloudtrail"
  kms_key_id                    = var.logs_kms_key_arn
  include_global_service_events = true
  is_multi_region_trail         = true
  enable_log_file_validation    = true

  event_selector {
    read_write_type           = "All"
    include_management_events = true
    data_resource {
      type   = "AWS::S3::Object"
      values = ["arn:aws:s3:::${var.documents_bucket_name}/"]
    }
  }
  tags = var.tags
}

# ---------------- Macie on the documents bucket ----------------
resource "aws_macie2_account" "this" {
  finding_publishing_frequency = "FIFTEEN_MINUTES"
  status                       = "ENABLED"
}

resource "aws_macie2_classification_job" "documents" {
  count      = var.enable_macie_job ? 1 : 0
  name       = "${var.name}-documents"
  job_type   = "SCHEDULED"
  depends_on = [aws_macie2_account.this]
  schedule_frequency {
    weekly_schedule = "SUNDAY"
  }
  s3_job_definition {
    bucket_definitions {
      account_id = data.aws_caller_identity.current.account_id
      buckets    = [var.documents_bucket_name]
    }
  }
  sampling_percentage = 10
  tags                = var.tags
}

output "guardduty_detector_id" { value = aws_guardduty_detector.this.id }
