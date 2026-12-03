# One environment's platform. Composed by envs/{dev,staging,prod}; only sizes/flags differ per env.

terraform {
  required_providers {
    aws = {
      source                = "hashicorp/aws"
      configuration_aliases = [aws.us_east_1]
    }
    random = {
      source = "hashicorp/random"
    }
  }
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  name       = "insureco-${var.env}"
  # Secrets Manager namespace shared with Helm (global.secretPrefix) and the ESO policy
  secret_prefix = "insureco/${var.env}"
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  tags = {
    Project     = "insureco"
    Environment = var.env
    ManagedBy   = "terraform"
  }

  # Service accounts in namespace `insureco` (D20). Each gets its own DB + Pod Identity role.
  services = ["identity", "policy", "underwriting", "claims", "payment", "document", "notification", "knowledge", "agent"]
}

# ============================== Foundations ==============================
module "kms" {
  source = "../modules/kms"
  name   = local.name
  tags   = local.tags
}

module "network" {
  source             = "../modules/network"
  name               = local.name
  cidr               = var.vpc_cidr
  azs                = var.azs
  single_nat_gateway = var.single_nat_gateway
  logs_kms_key_arn   = module.kms.key_arns["logs"]
  tags               = local.tags
}

module "s3" {
  source        = "../modules/s3"
  name          = local.name
  kms_key_arn   = module.kms.key_arns["s3-docs"]
  force_destroy = var.env == "dev"
  tags          = local.tags
}

# ============================== Identity ==============================
module "cognito" {
  source              = "../modules/cognito"
  name                = local.name
  domain_prefix       = local.name
  callback_urls       = concat(["https://${var.domain_name}/auth/callback"], var.cognito_extra_callback_urls)
  logout_urls         = ["https://${var.domain_name}/"]
  deletion_protection = var.env == "prod"
  tags                = local.tags
}

# ============================== Bedrock ==============================
module "bedrock" {
  source           = "../modules/bedrock"
  name             = local.name
  extra_model_arns = var.bedrock_extra_model_arns
  invocation_logging = {
    enabled           = true
    log_text          = var.bedrock_log_prompt_text
    log_group_kms_arn = module.kms.key_arns["logs"]
    retention_days    = var.log_retention_days
  }
  tags = local.tags
}

# ============================== Per-service DB credentials ==============================
# Each service has its own database + login role (D6). RDS Proxy needs a secret per login;
# pods authenticate to the proxy with IAM tokens, so the password never reaches the pod.
resource "random_password" "db" {
  for_each = toset(concat(local.services, ["migrator"]))
  length   = 40
  special  = false
}

resource "aws_secretsmanager_secret" "db" {
  for_each   = random_password.db
  # Path matches deploy/helm global.secretPrefix (insureco/<env>) + remoteKey db/<svc>-service
  name       = each.key == "migrator" ? "${local.secret_prefix}/db/migrator" : "${local.secret_prefix}/db/${each.key}-service"
  kms_key_id = module.kms.key_arns["secrets"]
  tags       = local.tags
}

resource "aws_secretsmanager_secret_version" "db" {
  for_each  = random_password.db
  secret_id = aws_secretsmanager_secret.db[each.key].id
  secret_string = jsonencode({
    username = "${replace(each.key, "-", "_")}_svc"
    password = each.value.result
    dbname   = each.key == "migrator" ? "insureco_admin" : "${replace(each.key, "-", "_")}_db"
    # Consumed by Helm ExternalSecret (property `url`). Password auth via RDS Proxy; switch to IAM tokens later.
    url = "postgresql+psycopg://${replace(each.key, "-", "_")}_svc:${each.value.result}@${module.rds.proxy_endpoint}:5432/${each.key == "migrator" ? "insureco_admin" : "${replace(each.key, "-", "_")}_db"}?sslmode=require"
  })
}

# ============================== App secrets for Helm ExternalSecrets ==============================
resource "aws_secretsmanager_secret" "m2m" {
  for_each   = module.cognito.m2m_client_ids
  name       = "${local.secret_prefix}/cognito/m2m/${each.key}-service"
  kms_key_id = module.kms.key_arns["secrets"]
  tags       = local.tags
}

resource "aws_secretsmanager_secret_version" "m2m" {
  for_each  = module.cognito.m2m_client_ids
  secret_id = aws_secretsmanager_secret.m2m[each.key].id
  secret_string = jsonencode({
    client_id     = each.value
    client_secret = module.cognito.m2m_client_secrets[each.key]
    token_url     = "https://${module.cognito.hosted_ui_domain}/oauth2/token"
  })
}

# Third-party credentials: Terraform creates the empty secret; operators put the value (never in git/state).
resource "aws_secretsmanager_secret" "integrations" {
  for_each   = toset(["psp", "kyc", "hospital-network", "whatsapp"])
  name       = "${local.secret_prefix}/integrations/${each.key}"
  kms_key_id = module.kms.key_arns["secrets"]
  tags       = local.tags
}

# ============================== Pod Identity policies ==============================
locals {
  proxy_id      = element(split(":", module.rds.proxy_arn), 6)
  msk_uuid      = element(split("/", module.msk.cluster_arn), 2)
  msk_topic_arn = "arn:aws:kafka:${local.region}:${local.account_id}:topic/${module.msk.cluster_name}/${local.msk_uuid}"
  msk_group_arn = "arn:aws:kafka:${local.region}:${local.account_id}:group/${module.msk.cluster_name}/${local.msk_uuid}"
  docs_arn      = module.s3.bucket_arns["documents"]
  # constructed (not module output): the domain's access policy references these pod roles, so the roles come first
  opensearch_domain_arn = "arn:aws:es:${local.region}:${local.account_id}:domain/${local.name}"
  kb_arn        = module.s3.bucket_arns["knowledge-base"]

  # extra statements per service, on top of the common DB + Kafka-consume baseline
  service_extra_statements = {
    identity = [
      { Effect = "Allow", Action = ["cognito-idp:Admin*", "cognito-idp:ListUsers", "cognito-idp:ListUsersInGroup"], Resource = [module.cognito.user_pool_arn] },
    ]
    policy = [
      { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject"], Resource = ["${local.docs_arn}/clean/policies/*"] },
    ]
    underwriting = []
    claims       = []
    payment = [
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = ["arn:aws:secretsmanager:${local.region}:${local.account_id}:secret:${local.name}/psp/*"] },
    ]
    document = [
      { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"], Resource = ["${local.docs_arn}/*"] },
      { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.docs_arn] },
      { Effect = "Allow", Action = ["textract:AnalyzeDocument", "textract:StartDocumentAnalysis", "textract:GetDocumentAnalysis", "textract:AnalyzeExpense", "textract:AnalyzeID"], Resource = ["*"] },
    ]
    notification = [
      { Effect = "Allow", Action = ["ses:SendEmail", "ses:SendTemplatedEmail"], Resource = ["*"] },
      { Effect = "Allow", Action = ["sns:Publish"], Resource = ["*"], Condition = { StringEquals = { "sns:Protocol" = "sms" } } },
    ]
    knowledge = concat(
      [
        { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.kb_arn}/*"] },
        { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.kb_arn] },
        { Effect = "Allow", Action = ["es:ESHttpGet", "es:ESHttpPost", "es:ESHttpPut", "es:ESHttpDelete", "es:ESHttpHead"], Resource = ["${local.opensearch_domain_arn}/*"] },
      ],
      jsondecode(module.bedrock.embeddings_policy_json).Statement,
      jsondecode(module.bedrock.llm_policy_json).Statement, # Haiku re-rank / query rewrite
    )
    agent = jsondecode(module.bedrock.llm_policy_json).Statement
  }

  workload_policies = merge(
    {
      for svc in local.services : "${svc}-service" => {
        namespace       = "insureco"
        service_account = "${svc}-service"
        policy_json = jsonencode({
          Version = "2012-10-17"
          Statement = concat(
            [
              { Sid = "DbConnect", Effect = "Allow", Action = ["rds-db:connect"], Resource = ["arn:aws:rds-db:${local.region}:${local.account_id}:dbuser:${local.proxy_id}/${svc}_svc"] },
              { Sid = "KafkaConnect", Effect = "Allow", Action = ["kafka-cluster:Connect", "kafka-cluster:DescribeCluster"], Resource = [module.msk.cluster_arn] },
              { Sid = "KafkaConsume", Effect = "Allow", Action = ["kafka-cluster:DescribeTopic", "kafka-cluster:ReadData"], Resource = ["${local.msk_topic_arn}/insureco.*"] },
              { Sid = "KafkaGroup", Effect = "Allow", Action = ["kafka-cluster:AlterGroup", "kafka-cluster:DescribeGroup"], Resource = ["${local.msk_group_arn}/${svc}-*"] },
            ],
            local.service_extra_statements[svc],
          )
        })
      }
    },
    {
      outbox-relay = {
        namespace       = "insureco-jobs"
        service_account = "outbox-relay"
        policy_json = jsonencode({
          Version = "2012-10-17"
          Statement = [
            { Effect = "Allow", Action = ["kafka-cluster:Connect", "kafka-cluster:DescribeCluster", "kafka-cluster:WriteDataIdempotently"], Resource = [module.msk.cluster_arn] },
            { Effect = "Allow", Action = ["kafka-cluster:DescribeTopic", "kafka-cluster:WriteData", "kafka-cluster:CreateTopic", "kafka-cluster:AlterTopic"], Resource = ["${local.msk_topic_arn}/insureco.*"] },
            { Effect = "Allow", Action = ["rds-db:connect"], Resource = [for s in local.services : "arn:aws:rds-db:${local.region}:${local.account_id}:dbuser:${local.proxy_id}/${s}_svc"] },
          ]
        })
      }
      db-migrate = {
        namespace       = "insureco-jobs"
        service_account = "db-migrate"
        policy_json = jsonencode({
          Version = "2012-10-17"
          Statement = [
            { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = concat([module.rds.master_secret_arn], [for s in aws_secretsmanager_secret.db : s.arn]) },
            { Effect = "Allow", Action = ["kms:Decrypt"], Resource = [module.kms.key_arns["secrets"]] },
            { Effect = "Allow", Action = ["es:ESHttp*"], Resource = ["${local.opensearch_domain_arn}/*"] },
          ]
        })
      }
      external-secrets = {
        namespace       = "external-secrets"
        service_account = "external-secrets"
        policy_json = jsonencode({
          Version = "2012-10-17"
          Statement = [
            { Effect = "Allow", Action = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"], Resource = ["arn:aws:secretsmanager:${local.region}:${local.account_id}:secret:${local.secret_prefix}/*"] },
            { Effect = "Allow", Action = ["kms:Decrypt"], Resource = [module.kms.key_arns["secrets"]] },
          ]
        })
      }
      adot-collector = {
        namespace       = "observability"
        service_account = "adot-collector"
        policy_json     = module.observability.collector_policy_json
      }
      amp-ingest = {
        namespace       = "observability"
        service_account = "amp-ingest"
        policy_json     = module.observability.collector_policy_json
      }
      fluent-bit = {
        namespace       = "observability"
        service_account = "fluent-bit"
        policy_json     = module.observability.collector_policy_json
      }
      kyverno = {
        namespace       = "kyverno"
        service_account = "kyverno-admission-controller"
        policy_json = jsonencode({
          Version = "2012-10-17"
          Statement = [
            { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = ["*"] },
            { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:DescribeImages"], Resource = ["arn:aws:ecr:${local.region}:${var.ecr_account_id}:repository/insureco/*"] },
          ]
        })
      }
      # TODO(phase 0): attach the pinned upstream AWS Load Balancer Controller IAM policy here
      # (docs: kubernetes-sigs/aws-load-balancer-controller docs/install/iam_policy.json for the chart version in deploy/helm/platform).
      # KEDA uses identityOwner: workload (assumes each service's own role) and needs no policy of its own.
      # aws-privateca-issuer: add when the AWS Private CA for ALB→Envoy TLS is created.
    },
  )
}

# ============================== Compute ==============================
module "eks" {
  source                     = "../modules/eks"
  name                       = local.name
  vpc_id                     = module.network.vpc_id
  subnet_ids                 = module.network.app_subnet_ids
  public_access_cidrs        = var.eks_public_access_cidrs
  eks_kms_key_arn            = module.kms.key_arns["eks"]
  logs_kms_key_arn           = module.kms.key_arns["logs"]
  system_node_count          = var.system_node_count
  log_retention_days         = var.log_retention_days
  admin_role_arns            = var.eks_admin_role_arns
  workload_policies          = local.workload_policies
  tags                       = local.tags
}

# GitHub deploy role → cluster admin (helm installs CRDs via the platform chart).
# Kept outside the module so for_each there only sees plan-time-known ARNs.
resource "aws_eks_access_entry" "github_deploy" {
  cluster_name  = module.eks.cluster_name
  principal_arn = module.github_oidc.role_arns["deploy-${var.env}"]
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "github_deploy" {
  cluster_name  = module.eks.cluster_name
  principal_arn = module.github_oidc.role_arns["deploy-${var.env}"]
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  access_scope {
    type = "cluster"
  }
  depends_on = [aws_eks_access_entry.github_deploy]
}

# ============================== Data ==============================
locals {
  data_clients = [module.eks.cluster_security_group_id]
}

module "rds" {
  source                    = "../modules/rds"
  name                      = local.name
  vpc_id                    = module.network.vpc_id
  subnet_ids                = module.network.data_subnet_ids
  client_security_group_ids = local.data_clients
  kms_key_arn               = module.kms.key_arns["rds"]
  secrets_kms_key_arn       = module.kms.key_arns["secrets"]
  instance_class            = var.rds.instance_class
  multi_az                  = var.rds.multi_az
  allocated_storage         = var.rds.allocated_storage
  deletion_protection       = var.rds.deletion_protection
  service_db_secret_arns    = [for k, s in aws_secretsmanager_secret.db : s.arn if k != "migrator"]
  tags                      = local.tags
}

module "elasticache" {
  source                    = "../modules/elasticache"
  name                      = local.name
  vpc_id                    = module.network.vpc_id
  subnet_ids                = module.network.data_subnet_ids
  client_security_group_ids = local.data_clients
  kms_key_arn               = module.kms.key_arns["elasticache"]
  secrets_kms_key_arn       = module.kms.key_arns["secrets"]
  node_type                 = var.cache.node_type
  num_shards                = var.cache.num_shards
  replicas_per_shard        = var.cache.replicas_per_shard
  tags                      = local.tags
}

module "opensearch" {
  source                    = "../modules/opensearch"
  name                      = local.name
  vpc_id                    = module.network.vpc_id
  subnet_ids                = slice(module.network.data_subnet_ids, 0, var.opensearch.zones)
  client_security_group_ids = local.data_clients
  kms_key_arn               = module.kms.key_arns["opensearch"]
  logs_kms_key_arn          = module.kms.key_arns["logs"]
  instance_type             = var.opensearch.instance_type
  instance_count            = var.opensearch.instance_count
  dedicated_master          = var.opensearch.dedicated_master
  ebs_volume_gb             = var.opensearch.ebs_volume_gb
  # db-migrate's role also bootstraps index templates + the hybrid search pipeline (FGAC master).
  master_role_arn  = module.eks.pod_role_arns["db-migrate"]
  client_role_arns = [module.eks.pod_role_arns["knowledge-service"]]
  tags             = local.tags
}

module "msk" {
  source                    = "../modules/msk"
  name                      = local.name
  vpc_id                    = module.network.vpc_id
  subnet_ids                = module.network.data_subnet_ids
  client_security_group_ids = local.data_clients
  kms_key_arn               = module.kms.key_arns["msk"]
  logs_kms_key_arn          = module.kms.key_arns["logs"]
  broker_instance_type      = var.msk.broker_instance_type
  broker_volume_gb          = var.msk.broker_volume_gb
  tags                      = local.tags
}

# ============================== Edge ==============================
module "edge" {
  source = "../modules/edge"
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  name                    = local.name
  domain_name             = var.domain_name
  hosted_zone_id          = var.hosted_zone_id
  spa_bucket_name         = "${local.name}-spa-${local.account_id}"
  alb_origin_domain       = var.alb_origin_domain
  logs_bucket_domain_name = "${module.s3.bucket_names["logs"]}.s3.amazonaws.com"
  geo_allow               = var.geo_allow
  tags                    = local.tags
}

# ============================== Observability & security ==============================
module "observability" {
  source                 = "../modules/observability"
  name                   = local.name
  logs_kms_key_arn       = module.kms.key_arns["logs"]
  app_log_retention_days = var.log_retention_days
  alarm_emails           = var.alarm_emails
  rds_instance_id        = local.name
  opensearch_domain_name = local.name
  msk_cluster_name       = local.name
  tags                   = local.tags
}

module "security_baseline" {
  source                = "../modules/security-baseline"
  name                  = local.name
  trail_bucket_name     = module.s3.bucket_names["audit-archive"]
  logs_kms_key_arn      = module.kms.key_arns["logs"]
  documents_bucket_name = module.s3.bucket_names["documents"]
  enable_macie_job      = var.env != "dev"
  tags                  = local.tags
}

# ============================== CI/CD access ==============================
module "github_oidc" {
  source            = "../modules/github-oidc"
  github_repository = var.github_repository
  create_provider   = var.create_github_oidc_provider
  roles = {
    "deploy-${var.env}" = {
      subjects = ["environment:${var.env}"]
      policy_json = jsonencode({
        Version = "2012-10-17"
        Statement = [
          { Effect = "Allow", Action = ["eks:DescribeCluster"], Resource = ["arn:aws:eks:${local.region}:${local.account_id}:cluster/${local.name}"] },
          { Effect = "Allow", Action = ["s3:PutObject", "s3:DeleteObject", "s3:ListBucket"], Resource = ["arn:aws:s3:::${local.name}-spa-${local.account_id}", "arn:aws:s3:::${local.name}-spa-${local.account_id}/*"] },
          { Effect = "Allow", Action = ["cloudfront:CreateInvalidation"], Resource = ["*"] },
        ]
      })
    }
  }
  tags = local.tags
}
