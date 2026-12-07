locals {
  role_trust = nonsensitive(jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowECSTasksAssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = var.aws_account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:ecs:${var.aws_region}:${var.aws_account_id}:*" }
      }
    }]
  }))
  role_tags = {
    Project     = "DeepInvestigator"
    Environment = "dev"
    ManagedBy   = "manual"
    Milestone   = "M6.5"
  }
}

resource "aws_iam_role" "task" {
  name                 = "deepinvestigator-ecs-task-role"
  description          = "Allows the DeepInvestigator application running on ECS Fargate to read technical documents from S3 using temporary AWS credentials."
  max_session_duration = 3600
  assume_role_policy   = local.role_trust
  tags                 = merge(local.role_tags, { Component = "ecs-task" })
}

resource "aws_iam_role" "execution" {
  name                 = "deepinvestigator-ecs-execution-role"
  description          = "Allows ECS Fargate to pull DeepInvestigator container images from ECR and publish logs to CloudWatch."
  max_session_duration = 3600
  assume_role_policy   = local.role_trust
  tags                 = merge(local.role_tags, { Component = "ecs-execution" })
}

resource "aws_iam_policy" "task" {
  name        = "DeepInvestigatorS3ReadOnlyPolicy"
  description = "Allows DeepInvestigator ECS tasks to list and read documents from the dedicated S3 manuals prefix."
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "ListManualsPrefix"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.documents.arn
        Condition = { StringLike = { "s3:prefix" = ["documents/manuals/", "documents/manuals/*"] } }
      },
      {
        Sid      = "ReadManuals"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.documents.arn}/documents/manuals/*"
      }
    ]
  })
}

resource "aws_iam_policy" "execution" {
  name        = "DeepInvestigatorECSExecutionPolicy"
  description = "Allows ECS Fargate to pull the DeepInvestigator image from ECR and publish logs to the dedicated CloudWatch log group."
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ECRAuthentication"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid      = "PullDeepInvestigatorImage"
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = aws_ecr_repository.application.arn
      },
      {
        Sid      = "WriteApplicationLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.application.arn}:log-stream:*"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "task" {
  role       = aws_iam_role.task.name
  policy_arn = aws_iam_policy.task.arn
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = aws_iam_policy.execution.arn
}
