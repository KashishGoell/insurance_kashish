variable "env" {
  type = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be dev, staging or prod"
  }
}
variable "azs" { type = list(string) }
variable "vpc_cidr" { type = string }
variable "single_nat_gateway" { type = bool }

variable "domain_name" { type = string }
variable "hosted_zone_id" { type = string }
variable "alb_origin_domain" {
  type        = string
  description = "Set after the platform chart created the ALB (two-phase apply)"
  default     = ""
}
variable "geo_allow" {
  type    = list(string)
  default = []
}

variable "eks_public_access_cidrs" {
  type    = list(string)
  default = []
}
variable "eks_admin_role_arns" {
  type        = list(string)
  description = "Break-glass/SSO admin roles (the GitHub deploy role is added automatically)"
  default     = []
}
variable "system_node_count" {
  type = object({ min = number, desired = number, max = number })
}

variable "rds" {
  type = object({
    instance_class      = string
    multi_az            = bool
    allocated_storage   = number
    deletion_protection = bool
  })
}
variable "cache" {
  type = object({
    node_type          = string
    num_shards         = number
    replicas_per_shard = number
  })
}
variable "opensearch" {
  type = object({
    instance_type    = string
    instance_count   = number
    zones            = number
    dedicated_master = object({ enabled = bool, type = string })
    ebs_volume_gb    = number
  })
}
variable "msk" {
  type = object({
    broker_instance_type = string
    broker_volume_gb     = number
  })
}

variable "github_repository" { type = string }
variable "create_github_oidc_provider" {
  type    = bool
  default = true
}
variable "ecr_account_id" {
  type        = string
  description = "shared account holding ECR"
}

variable "bedrock_log_prompt_text" {
  type    = bool
  default = false
}
variable "bedrock_extra_model_arns" {
  type    = list(string)
  default = []
}
variable "alarm_emails" {
  type    = list(string)
  default = []
}
variable "log_retention_days" {
  type    = number
  default = 90
}
variable "cognito_extra_callback_urls" {
  type    = list(string)
  default = []
}
