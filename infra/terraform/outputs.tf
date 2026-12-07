output "default_vpc_id" {
  value     = data.aws_vpc.default.id
  sensitive = true
}
output "default_subnet_ids" {
  value     = data.aws_subnets.default.ids
  sensitive = true
}
output "task_definition_arn" {
  value     = data.aws_ecs_task_definition.existing.arn
  sensitive = true
}
output "cluster_name" {
  value = aws_ecs_cluster.application.name
}
