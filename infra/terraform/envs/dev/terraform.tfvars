# No secrets in tfvars. Account-specific IDs below are placeholders to fill in.
env                = "dev"
azs                = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]
vpc_cidr           = "10.20.0.0/16"
single_nat_gateway = true

domain_name    = "dev.insureco.in"
hosted_zone_id = "Z00000000DEVZONE"
# alb_origin_domain = "<set after the platform chart creates the ALB>"

eks_public_access_cidrs = ["203.0.113.0/24"] # office/VPN egress (placeholder)
system_node_count       = { min = 2, desired = 2, max = 3 }

rds = {
  instance_class      = "db.t4g.medium"
  multi_az            = false
  allocated_storage   = 50
  deletion_protection = false
}
cache = {
  node_type          = "cache.t4g.small"
  num_shards         = 1
  replicas_per_shard = 0
}
opensearch = {
  instance_type    = "r7g.large.search"
  instance_count   = 1
  zones            = 1
  dedicated_master = { enabled = false, type = "" }
  ebs_volume_gb    = 50
}
msk = {
  broker_instance_type = "kafka.t3.small"
  broker_volume_gb     = 50
}

bedrock_log_prompt_text     = true # dev uses synthetic data only
log_retention_days          = 30
cognito_extra_callback_urls = ["http://localhost:5173/auth/callback"]

github_repository = "insureco/insurance"
ecr_account_id    = "111111111111"
