env                = "prod"
azs                = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]
vpc_cidr           = "10.40.0.0/16"
single_nat_gateway = false

domain_name    = "app.insureco.in"
hosted_zone_id = "Z00000000PRDZONE"
geo_allow      = ["IN"] # widen for NRI customers if required

eks_public_access_cidrs = [] # private endpoint only; deploys run from self-hosted runners inside the VPC
system_node_count       = { min = 3, desired = 3, max = 6 }

rds = {
  instance_class      = "db.r7g.xlarge"
  multi_az            = true
  allocated_storage   = 200
  deletion_protection = true
}
cache = {
  node_type          = "cache.r7g.large"
  num_shards         = 2
  replicas_per_shard = 2
}
opensearch = {
  instance_type    = "r7g.xlarge.search"
  instance_count   = 3
  zones            = 3
  dedicated_master = { enabled = true, type = "m7g.large.search" }
  ebs_volume_gb    = 200
}
msk = {
  broker_instance_type = "kafka.m7g.large"
  broker_volume_gb     = 500
}

bedrock_log_prompt_text = false # metadata only: prompts can contain policyholder PII
log_retention_days      = 365
alarm_emails            = ["oncall@insureco.in"]

github_repository = "insureco/insurance"
ecr_account_id    = "111111111111"
