# State bucket + KMS key come from ../../bootstrap (one per account). Native S3 locking (TF >= 1.10).
terraform {
  backend "s3" {
    bucket       = "insureco-tfstate-staging"
    key          = "platform/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    kms_key_id   = "alias/insureco-tfstate"
    use_lockfile = true
  }
}
