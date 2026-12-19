variable "region" {
  description = "AWS region."
  type        = string
  default     = "us-west-1"
}

variable "github_repo" {
  description = "GitHub repository allowed to assume the roles, as owner/name."
  type        = string
  default     = "n00shy/secret-portal"
}

variable "state_bucket" {
  description = "Name of the Terraform state bucket (printed by scripts/create-state-bucket.sh)."
  type        = string
}

variable "create_oidc_provider" {
  description = "Set to false if this account already has the GitHub OIDC provider."
  type        = bool
  default     = true
}
