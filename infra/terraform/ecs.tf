resource "aws_ecs_cluster" "application" {
  name = "deepinvestigator-dev"
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
  configuration {
    execute_command_configuration {
      logging = "DEFAULT"
    }
  }
  tags = {
    Project     = "DeepInvestigator"
    Environment = "dev"
    ManagedBy   = "manual"
    Component   = "ecs-cluster"
    Milestone   = "M6.5"
    Name        = "deepinvestigator-dev"
  }
}
