resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  tags           = merge(local.role_tags, { Component = "github-oidc", ManagedBy = "terraform", Milestone = "M6.8" })
}

resource "aws_iam_role" "github_deployment" {
  name        = "deepinvestigator-github-deployment-role"
  description = "Allows the main-branch GitHub Actions identity to run reviewed deployments."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:Ruunex1@77333365/DeepInvestigator@1479121182:ref:refs/heads/main"
        }
      }
    }]
  })
  tags = merge(local.role_tags, { Component = "github-deployment", ManagedBy = "terraform", Milestone = "M6.8" })
}

resource "aws_iam_policy" "github_deployment" {
  name        = "DeepInvestigatorGitHubDeploymentPolicy"
  description = "Allows scoped image publication and standalone ECS smoke tasks."
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrAuthorization"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid    = "PublishAndVerifyImage"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImages",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart"
        ]
        Resource = aws_ecr_repository.application.arn
      },
      {
        Sid      = "DescribeTaskDefinition"
        Effect   = "Allow"
        Action   = "ecs:DescribeTaskDefinition"
        Resource = "*"
      },
      {
        Sid      = "RegisterTaskDefinition"
        Effect   = "Allow"
        Action   = "ecs:RegisterTaskDefinition"
        Resource = "${data.aws_ecs_task_definition.existing.arn_without_revision}:*"
        Condition = {
          "ForAllValues:StringEquals" = { "ecs:compute-compatibility" = ["FARGATE"] }
          Null                        = { "ecs:compute-compatibility" = "false" }
          StringEquals                = { "ecs:privileged" = "false" }
          NumericEquals               = { "ecs:task-cpu" = 512, "ecs:task-memory" = 1024 }
        }
      },
      {
        Sid      = "RunTaskInApplicationCluster"
        Effect   = "Allow"
        Action   = "ecs:RunTask"
        Resource = "${data.aws_ecs_task_definition.existing.arn_without_revision}:*"
        Condition = {
          ArnEquals = { "ecs:cluster" = aws_ecs_cluster.application.arn }
          "ForAllValues:ArnEquals" = {
            "ecs:capacity-provider" = [
              "arn:aws:ecs:${var.aws_region}:${nonsensitive(var.aws_account_id)}:capacity-provider/FARGATE"
            ]
          }
          Null = { "ecs:capacity-provider" = "false" }
          StringEquals = {
            "ecs:enable-execute-command" = "false"
            "ecs:enable-ebs-volumes"     = "false"
          }
          NumericEquals = { "ecs:task-cpu" = 512, "ecs:task-memory" = 1024 }
        }
      },
      {
        Sid      = "InspectAndStopApplicationClusterTasks"
        Effect   = "Allow"
        Action   = ["ecs:DescribeTasks", "ecs:StopTask"]
        Resource = "arn:aws:ecs:${var.aws_region}:${nonsensitive(var.aws_account_id)}:task/${aws_ecs_cluster.application.name}/*"
        Condition = {
          ArnEquals = { "ecs:cluster" = aws_ecs_cluster.application.arn }
        }
      },
      {
        Sid      = "ReadApplicationLogGroup"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogStreams", "logs:FilterLogEvents"]
        Resource = aws_cloudwatch_log_group.application.arn
      },
      {
        Sid      = "ReadApplicationLogStreams"
        Effect   = "Allow"
        Action   = "logs:GetLogEvents"
        Resource = "${aws_cloudwatch_log_group.application.arn}:log-stream:*"
      },
      {
        Sid      = "PassOnlyExistingEcsRoles"
        Effect   = "Allow"
        Action   = "iam:PassRole"
        Resource = [aws_iam_role.execution.arn, aws_iam_role.task.arn]
        Condition = {
          StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" }
        }
      }
    ]
  })
  tags = merge(local.role_tags, { Component = "github-deployment", ManagedBy = "terraform", Milestone = "M6.8" })
}

resource "aws_iam_role_policy_attachment" "github_deployment" {
  role       = aws_iam_role.github_deployment.name
  policy_arn = aws_iam_policy.github_deployment.arn
}
