terraform {
  required_version = ">= 1.17.2, < 1.18.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.66.0"
    }
  }
}
