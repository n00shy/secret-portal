variable "region" {
  description = "AWS region."
  type        = string
  default     = "us-west-1"
}

variable "instance_type" {
  description = "Must be a Graviton (arm64) type: the images are built for amd64 and arm64, the AMI is arm64."
  type        = string
  default     = "t4g.medium"

  validation {
    condition     = can(regex("^[a-z]+[0-9]+g[a-z]*\\.", var.instance_type))
    error_message = "Use a Graviton instance type such as t4g.medium."
  }
}

variable "root_volume_gb" {
  description = "Root disk size. Rebuildable, so it is not backed up."
  type        = number
  default     = 20
}

variable "data_volume_gb" {
  description = "Persistent disk for the SQLite database and monitoring data. Snapshotted daily."
  type        = number
  default     = 10
}

variable "k3s_version" {
  description = "Pinned k3s release."
  type        = string
  default     = "v1.37.4+k3s1"
}

variable "alert_email" {
  description = "Receives the budget alerts."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly cost limit that triggers alerts."
  type        = number
  default     = 35
}

variable "ssm_prefix" {
  description = "SSM Parameter Store path that holds the application's secrets."
  type        = string
  default     = "/secret-portal"
}

variable "permissions_boundary_arn" {
  description = "Output permissions_boundary_arn of infra/bootstrap."
  type        = string
}

variable "dlm_role_arn" {
  description = "Output dlm_role_arn of infra/bootstrap."
  type        = string
}
