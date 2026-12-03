# ECR (D18) — lives in the `shared` account; env accounts pull via the repository policy.
# Immutable tags, scan on push (enhanced scanning via Inspector is enabled account-wide in security-baseline),
# KMS encryption, lifecycle keeps the last 50 release tags.

variable "name_prefix" {
  type    = string
  default = "insureco"
}
variable "repositories" {
  type = list(string)
  default = [
    "identity-service", "policy-service", "underwriting-service", "claims-service", "payment-service",
    "document-service", "notification-service", "knowledge-service", "agent-service", "bff-service",
    "frontend", "outbox-relay", "db-migrate",
  ]
}
variable "kms_key_arn" { type = string }
variable "pull_account_ids" {
  type        = list(string)
  description = "dev/staging/prod account IDs allowed to pull"
  default     = []
}
variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_ecr_repository" "this" {
  for_each             = toset(var.repositories)
  name                 = "${var.name_prefix}/${each.value}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = var.kms_key_arn
  }
  tags = var.tags
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "expire untagged after 7 days"
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 7 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "keep last 50 sha- tags"
        selection    = { tagStatus = "tagged", tagPrefixList = ["sha-"], countType = "imageCountMoreThan", countNumber = 50 }
        action       = { type = "expire" }
      },
    ]
  })
}

data "aws_iam_policy_document" "pull" {
  count = length(var.pull_account_ids) > 0 ? 1 : 0
  statement {
    sid     = "CrossAccountPull"
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    principals {
      type        = "AWS"
      identifiers = [for a in var.pull_account_ids : "arn:aws:iam::${a}:root"]
    }
  }
}

resource "aws_ecr_repository_policy" "this" {
  for_each   = length(var.pull_account_ids) > 0 ? aws_ecr_repository.this : {}
  repository = each.value.name
  policy     = data.aws_iam_policy_document.pull[0].json
}

output "repository_urls" {
  value = { for k, v in aws_ecr_repository.this : k => v.repository_url }
}
output "repository_arns" {
  value = [for v in aws_ecr_repository.this : v.arn]
}
