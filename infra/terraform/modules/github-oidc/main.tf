# GitHub Actions → AWS via OIDC (no static keys, D18).
# Roles are scoped by `sub` claim: a deploy role is assumable only from the matching GitHub
# *environment* (which carries required reviewers for prod), never from pull_request runs.

variable "github_repository" {
  type        = string
  description = "owner/repo"
}
variable "create_provider" {
  type    = bool
  default = true
}
variable "roles" {
  type = map(object({
    subjects    = list(string) # e.g. ["environment:prod"], ["ref:refs/heads/main"]
    policy_json = string
  }))
}
variable "name_prefix" {
  type    = string
  default = "insureco"
}
variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  tags           = var.tags
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  provider_arn = var.create_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
}

data "aws_iam_policy_document" "assume" {
  for_each = var.roles
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.provider_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [for s in each.value.subjects : "repo:${var.github_repository}:${s}"]
    }
  }
}

resource "aws_iam_role" "this" {
  for_each             = var.roles
  name                 = "${var.name_prefix}-gha-${each.key}"
  assume_role_policy   = data.aws_iam_policy_document.assume[each.key].json
  max_session_duration = 3600
  tags                 = var.tags
}

resource "aws_iam_role_policy" "this" {
  for_each = var.roles
  role     = aws_iam_role.this[each.key].id
  policy   = each.value.policy_json
}

output "role_arns" {
  value = { for k, v in aws_iam_role.this : k => v.arn }
}
