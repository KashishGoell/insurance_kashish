# Amazon Bedrock access (D3/D4). Model access itself (EULA / "request access") is granted once per
# account in the console or via the Bedrock API; it is not a Terraform resource.
#
# Outputs least-privilege IAM policy documents consumed by Pod Identity roles:
#   llm_policy_json        → agent-service, knowledge-service (Claude Opus 5.5 + Haiku 5.5, invoke + stream)
#   embeddings_policy_json → knowledge-service (Titan Text Embeddings V2)
#
# VERIFY before apply:
#   * the model IDs are served in var.region (ap-south-1). If only a cross-region inference profile
#     exists, add its ARN to var.extra_model_arns AND get compliance sign-off (inference may leave India).
#   * the IAM action names for the Messages-API "Mantle" endpoint used by AnthropicBedrockMantle;
#     they are listed in var.mantle_actions so they can be corrected without touching the module.

variable "name" { type = string }
variable "llm_model_ids" {
  type    = list(string)
  default = ["anthropic.claude-opus-5-5", "anthropic.claude-haiku-5-5"]
}
variable "embedding_model_ids" {
  type    = list(string)
  default = ["amazon.titan-embed-text-v2:0"]
}
variable "extra_model_arns" {
  type        = list(string)
  description = "Inference-profile ARNs, if cross-region inference is approved"
  default     = []
}
variable "mantle_actions" {
  type        = list(string)
  description = "IAM actions required by the Bedrock Mantle (Messages API) endpoint - fill in from the AWS docs; empty = statement omitted"
  default     = []
}
variable "invocation_logging" {
  type = object({
    enabled           = bool
    log_text          = bool # full prompts/completions — keep false in prod (PII risk, even after redaction)
    log_group_kms_arn = string
    retention_days    = number
  })
}
variable "tags" {
  type    = map(string)
  default = {}
}

data "aws_region" "current" {}
data "aws_partition" "current" {}

locals {
  fm_arn = "arn:${data.aws_partition.current.partition}:bedrock:${data.aws_region.current.region}::foundation-model"
}

data "aws_iam_policy_document" "llm" {
  statement {
    sid       = "InvokeClaude"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = concat([for m in var.llm_model_ids : "${local.fm_arn}/${m}"], var.extra_model_arns)
  }
  dynamic "statement" {
    for_each = length(var.mantle_actions) > 0 ? [1] : []
    content {
      sid       = "MantleMessagesApi"
      actions   = var.mantle_actions
      resources = ["*"] # narrow once the Mantle resource ARN format is confirmed
    }
  }
  statement {
    sid       = "DenyEverythingElse"
    effect    = "Deny"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    not_resources = concat(
      [for m in concat(var.llm_model_ids, var.embedding_model_ids) : "${local.fm_arn}/${m}"],
      var.extra_model_arns,
    )
  }
}

data "aws_iam_policy_document" "embeddings" {
  statement {
    sid       = "InvokeEmbeddings"
    actions   = ["bedrock:InvokeModel"]
    resources = [for m in var.embedding_model_ids : "${local.fm_arn}/${m}"]
  }
}

# ---------------- Model invocation logging (account + region scoped) ----------------
resource "aws_cloudwatch_log_group" "invocations" {
  count             = var.invocation_logging.enabled ? 1 : 0
  name              = "/aws/bedrock/${var.name}/invocations"
  retention_in_days = var.invocation_logging.retention_days
  kms_key_id        = var.invocation_logging.log_group_kms_arn
  tags              = var.tags
}

resource "aws_iam_role" "logging" {
  count = var.invocation_logging.enabled ? 1 : 0
  name  = "${var.name}-bedrock-logging"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "bedrock.amazonaws.com" }
    }]
  })
  tags = var.tags
}

resource "aws_iam_role_policy" "logging" {
  count = var.invocation_logging.enabled ? 1 : 0
  role  = aws_iam_role.logging[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.invocations[0].arn}:*"
    }]
  })
}

resource "aws_bedrock_model_invocation_logging_configuration" "this" {
  count = var.invocation_logging.enabled ? 1 : 0
  logging_config {
    text_data_delivery_enabled      = var.invocation_logging.log_text
    embedding_data_delivery_enabled = false
    image_data_delivery_enabled     = false
    video_data_delivery_enabled     = false
    cloudwatch_config {
      log_group_name = aws_cloudwatch_log_group.invocations[0].name
      role_arn       = aws_iam_role.logging[0].arn
    }
  }
}

output "llm_policy_json" { value = data.aws_iam_policy_document.llm.json }
output "embeddings_policy_json" { value = data.aws_iam_policy_document.embeddings.json }
