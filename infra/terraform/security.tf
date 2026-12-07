resource "aws_security_group" "ecs" {
  name        = "deepinvestigator-ecs-sg"
  description = "Restricts DeepInvestigator Fargate API access to the developer IP"
  vpc_id      = data.aws_vpc.default.id
  tags = {
    Name        = "deepinvestigator-ecs-sg"
    Milestone   = "M6.5"
    Component   = "networking"
    Environment = "dev"
    ManagedBy   = "manual"
    Project     = "DeepInvestigator"
  }
}

resource "aws_vpc_security_group_ingress_rule" "api" {
  security_group_id = aws_security_group.ecs.id
  cidr_ipv4         = nonsensitive(var.developer_ipv4_cidr)
  from_port         = 8000
  to_port           = 8000
  ip_protocol       = "tcp"
  description       = "Developer access to FastAPI"
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.ecs.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  description       = "HTTPS access to AWS service endpoints"
}
