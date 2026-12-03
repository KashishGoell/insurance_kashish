env                = "staging"
azs                = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]
vpc_cidr           = "10.30.0.0/16"
single_nat_gateway = false

domain_name    = "staging.insureco.in"
hosted_zone_id = "Z00000000STGZONE"
geo_allow      = ["IN"]

eks_public_access_cidrs = ["203.0.113.0/24"]
system_node_count       = { min = 3, desired = 3, max = 4 }

rds = {
  instance_class      = "db.r7g.large"
  multi_az            = true
  allocated_storage   = 100
  deletion_protection = true
}
cache = {
  node_type          = "cache.r7g.large"
  num_shards         = 1
  replicas_per_shard = 1
}
opensearch = {
  instance_type    = "r7g.large.search"
  instance_count   = 3
  zones            = 3
  dedicated_master = { enabled = false, type = "" }
  ebs_volume_gb    = 100
}
msk = {
  broker_instance_type = "kafka.m7g.large"
  broker_volume_gb     = 100
}

log_retention_days = 90

github_repository = "insureco/insurance"
ecr_account_id    = "111111111111"
