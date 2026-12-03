# Amazon Cognito (D13/D14): one user pool; groups = RBAC roles; OAuth2/OIDC auth-code + PKCE for
# web and mobile; MFA (TOTP). Pool MFA is OPTIONAL (customers choose); staff MFA is mandatory because
# identity-service invites staff with AdminSetUserMFAPreference(TOTP enabled + preferred), and Cognito
# then always challenges them. identity-service also refuses to assign a staff group to a user without TOTP;
# threat protection (advanced security) ENFORCED; M2M resource server with one scope per service.
# ABAC attributes (branch, region, product_lines, authority_limit) are custom attributes,
# writable only by the admin API (not by app clients).

variable "name" { type = string }
variable "domain_prefix" { type = string }
variable "callback_urls" { type = list(string) }
variable "logout_urls" { type = list(string) }
variable "mobile_callback_urls" {
  type    = list(string)
  default = ["insureco://auth/callback"]
}
variable "deletion_protection" {
  type    = bool
  default = true
}
variable "tags" {
  type    = map(string)
  default = {}
}

locals {
  roles = {
    customer        = { precedence = 60, description = "Policyholder - buy, view, claim, chat" }
    insurance_agent = { precedence = 50, description = "Human sales agent - manage assigned customers and policies" }
    operations      = { precedence = 40, description = "Customer support and policy servicing" }
    underwriter     = { precedence = 30, description = "Risk assessment, underwriting decisions, rating factors" }
    claims_officer  = { precedence = 20, description = "Claim review, approve/reject within authority limit, document validation" }
    admin           = { precedence = 10, description = "User/role management, configuration, monitoring" }
  }
  services = ["identity", "policy", "underwriting", "claims", "payment", "document", "notification", "knowledge", "agent"]
}

resource "aws_cognito_user_pool" "this" {
  name                = var.name
  deletion_protection = var.deletion_protection ? "ACTIVE" : "INACTIVE"

  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  username_configuration {
    case_sensitive = false
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 3
    password_history_size            = 5
  }

  mfa_configuration = "OPTIONAL"
  software_token_mfa_configuration {
    enabled = true
  }

  user_pool_add_ons {
    advanced_security_mode = "ENFORCED"
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  admin_create_user_config {
    allow_admin_create_user_only = false # customers self-register; staff are invited by admin
  }

  schema {
    name                = "email"
    attribute_data_type = "String"
    required            = true
    mutable             = true
    string_attribute_constraints {
      min_length = 3
      max_length = 254
    }
  }

  dynamic "schema" {
    for_each = {
      branch          = "String"
      region          = "String"
      product_lines   = "String"
      authority_limit = "Number"
      customer_id     = "String"
    }
    content {
      name                     = schema.key
      attribute_data_type      = schema.value
      mutable                  = true
      developer_only_attribute = false
      dynamic "string_attribute_constraints" {
        for_each = schema.value == "String" ? [1] : []
        content {
          min_length = 0
          max_length = 256
        }
      }
      dynamic "number_attribute_constraints" {
        for_each = schema.value == "Number" ? [1] : []
        content {
          min_value = 0
          max_value = 100000000
        }
      }
    }
  }

  tags = var.tags
}

resource "aws_cognito_user_pool_domain" "this" {
  domain       = var.domain_prefix
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_user_group" "role" {
  for_each     = local.roles
  name         = each.key
  user_pool_id = aws_cognito_user_pool.this.id
  precedence   = each.value.precedence
  description  = each.value.description
}

# ---------------- Public clients (PKCE, no secret) ----------------
locals {
  read_attributes  = ["email", "email_verified", "name", "custom:branch", "custom:region", "custom:product_lines", "custom:authority_limit", "custom:customer_id"]
  write_attributes = ["email", "name"] # custom:* only via admin API
}

resource "aws_cognito_user_pool_client" "web" {
  name                                 = "${var.name}-web"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  callback_urls                        = var.callback_urls
  logout_urls                          = var.logout_urls
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"]
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
  access_token_validity                = 15
  id_token_validity                    = 15
  refresh_token_validity               = 12
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "hours"
  }
  read_attributes  = local.read_attributes
  write_attributes = local.write_attributes
}

resource "aws_cognito_user_pool_client" "mobile" {
  name                                 = "${var.name}-mobile"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  callback_urls                        = var.mobile_callback_urls
  logout_urls                          = var.mobile_callback_urls
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"]
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
  access_token_validity                = 15
  id_token_validity                    = 15
  refresh_token_validity               = 30
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
  read_attributes  = local.read_attributes
  write_attributes = local.write_attributes
}

# ---------------- Machine-to-machine ----------------
resource "aws_cognito_resource_server" "services" {
  identifier   = "https://api.insureco.internal"
  name         = "insureco-services"
  user_pool_id = aws_cognito_user_pool.this.id

  dynamic "scope" {
    for_each = toset(local.services)
    content {
      scope_name        = "${scope.value}.write"
      scope_description = "System mutations on ${scope.value}-service"
    }
  }
  dynamic "scope" {
    for_each = toset(local.services)
    content {
      scope_name        = "${scope.value}.read"
      scope_description = "System reads on ${scope.value}-service"
    }
  }
}

# One confidential client per calling service; scopes = the documented call edges only.
variable "m2m_edges" {
  type        = map(list(string))
  description = "caller service => list of '<callee>.<read|write>' scopes"
  default = {
    underwriting = ["policy.write", "policy.read", "payment.write"]
    payment      = ["policy.write", "notification.write"]
    claims       = ["policy.read", "payment.write", "document.read", "notification.write"]
    policy       = ["notification.write", "payment.write"]
    document     = ["claims.write"]
    agent        = ["knowledge.read", "claims.write"]
    knowledge    = ["document.read"]
  }
}

resource "aws_cognito_user_pool_client" "m2m" {
  for_each                             = var.m2m_edges
  name                                 = "${var.name}-m2m-${each.key}"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["client_credentials"]
  allowed_oauth_scopes                 = [for s in each.value : "${aws_cognito_resource_server.services.identifier}/${s}"]
  supported_identity_providers         = ["COGNITO"]
  access_token_validity                = 5
  token_validity_units {
    access_token = "minutes"
  }
}

data "aws_region" "current" {}

output "user_pool_id" { value = aws_cognito_user_pool.this.id }
output "user_pool_arn" { value = aws_cognito_user_pool.this.arn }
output "issuer_url" { value = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.this.id}" }
output "jwks_url" { value = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.this.id}/.well-known/jwks.json" }
output "hosted_ui_domain" { value = "${aws_cognito_user_pool_domain.this.domain}.auth.${data.aws_region.current.region}.amazoncognito.com" }
output "web_client_id" { value = aws_cognito_user_pool_client.web.id }
output "mobile_client_id" { value = aws_cognito_user_pool_client.mobile.id }
output "m2m_client_ids" {
  value = { for k, v in aws_cognito_user_pool_client.m2m : k => v.id }
}
output "m2m_client_secrets" {
  value     = { for k, v in aws_cognito_user_pool_client.m2m : k => v.client_secret }
  sensitive = true
}
