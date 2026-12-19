output "public_ip" {
  value = aws_eip.node.public_ip
}

output "hostname" {
  description = "Temporary hostname that resolves to the Elastic IP (until a real domain exists)."
  value       = "${replace(aws_eip.node.public_ip, ".", "-")}.sslip.io"
}

output "instance_id" {
  value = aws_instance.node.id
}

output "shell_command" {
  description = "Open a shell on the node without SSH."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.node.id}"
}

output "kubernetes_api_tunnel" {
  description = "Forward the Kubernetes API to localhost:6443 (the kubeconfig on the node already allows 127.0.0.1)."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.node.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=6443,localPortNumber=6443"
}
