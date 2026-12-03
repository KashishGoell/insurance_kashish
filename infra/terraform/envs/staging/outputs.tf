output "platform" {
  description = "Feed into deploy/helm values (CI reads terraform output -json platform)"
  value       = module.platform
}
