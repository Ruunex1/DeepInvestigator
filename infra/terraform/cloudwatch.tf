resource "aws_cloudwatch_log_group" "application" {
  name              = "/ecs/deepinvestigator"
  retention_in_days = 7
  log_group_class   = "STANDARD"
  tags = {
    Project     = "DeepInvestigator"
    ManagedBy   = "manual"
    Milestone   = "M6.5"
    Environment = "dev"
    Component   = "observability"
    Name        = "deepinvestigator-logs"
  }
  lifecycle {
    prevent_destroy = true
  }
}
