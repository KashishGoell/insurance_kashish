# `shared` account: ECR registry + the CI role that pushes images (D2, D18).

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  backend "s3" {
    bucket       = "insureco-tfstate-shared"
    key          = "shared/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    kms_key_id   = "alias/insureco-tfstate"
    use_lockfile = true
  }
}

provider "aws" {
  region = "ap-south-1"
  default_tags {
    tags = { Project = "insureco", Environment = "shared", ManagedBy = "terraform" }
  }
}

variable "github_repository" { type = string }
variable "env_account_ids" {
  type        = list(string)
  description = "dev, staging, prod account IDs (image pull)"
}

module "kms" {
  source       = "../../modules/kms"
  name         = "insureco-shared"
  data_classes = ["ecr"]
}

module "ecr" {
  source           = "../../modules/ecr"
  kms_key_arn      = module.kms.key_arns["ecr"]
  pull_account_ids = var.env_account_ids
}

module "github_oidc" {
  source            = "../../modules/github-oidc"
  github_repository = var.github_repository
  roles = {
    # Push only from main and release tags — never from pull_request workflows.
    ci-push = {
      subjects = ["ref:refs/heads/main", "ref:refs/tags/v*"]
      policy_json = jsonencode({
        Version = "2012-10-17"
        Statement = [
          { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = ["*"] },
          {
            Effect = "Allow"
            Action = [
              "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
              "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:DescribeImages",
              "ecr:DescribeImageScanFindings",
            ]
            Resource = module.ecr.repository_arns
          },
          { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [module.kms.key_arns["ecr"]] },
        ]
      })
    }
  }
}

output "repository_urls" { value = module.ecr.repository_urls }
output "ci_push_role_arn" { value = module.github_oidc.role_arns["ci-push"] }
