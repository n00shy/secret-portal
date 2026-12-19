output "plan_role_arn" {
  description = "GitHub variable AWS_PLAN_ROLE_ARN."
  value       = aws_iam_role.plan.arn
}

output "apply_role_arn" {
  description = "GitHub variable AWS_APPLY_ROLE_ARN."
  value       = aws_iam_role.apply.arn
}

output "permissions_boundary_arn" {
  description = "GitHub variable PERMISSIONS_BOUNDARY_ARN."
  value       = aws_iam_policy.boundary.arn
}

output "dlm_role_arn" {
  description = "GitHub variable DLM_ROLE_ARN."
  value       = aws_iam_role.dlm.arn
}
