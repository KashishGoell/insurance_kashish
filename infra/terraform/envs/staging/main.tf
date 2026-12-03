module "platform" {
  source = "../../stack"
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  env                         = var.env
  azs                         = var.azs
  vpc_cidr                    = var.vpc_cidr
  single_nat_gateway          = var.single_nat_gateway
  domain_name                 = var.domain_name
  hosted_zone_id              = var.hosted_zone_id
  alb_origin_domain           = var.alb_origin_domain
  geo_allow                   = var.geo_allow
  eks_public_access_cidrs     = var.eks_public_access_cidrs
  eks_admin_role_arns         = var.eks_admin_role_arns
  system_node_count           = var.system_node_count
  rds                         = var.rds
  cache                       = var.cache
  opensearch                  = var.opensearch
  msk                         = var.msk
  github_repository           = var.github_repository
  ecr_account_id              = var.ecr_account_id
  bedrock_log_prompt_text     = var.bedrock_log_prompt_text
  bedrock_extra_model_arns    = var.bedrock_extra_model_arns
  alarm_emails                = var.alarm_emails
  log_retention_days          = var.log_retention_days
  cognito_extra_callback_urls = var.cognito_extra_callback_urls
}
