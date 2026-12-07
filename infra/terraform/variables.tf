variable "aws_region" {
  type    = string
  default = "eu-north-1"
  validation {
    condition     = var.aws_region == "eu-north-1"
    error_message = "This configuration describes the audited eu-north-1 environment."
  }
}

variable "aws_account_id" {
  type      = string
  sensitive = true
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Provide the intended 12-digit AWS account ID."
  }
}

variable "bucket_name" {
  type = string
  validation {
    condition     = length(var.bucket_name) >= 3 && length(var.bucket_name) <= 63
    error_message = "Provide the existing bucket name."
  }
}

variable "developer_ipv4_cidr" {
  type      = string
  sensitive = true
  validation {
    condition     = can(cidrhost(var.developer_ipv4_cidr, 0)) && endswith(var.developer_ipv4_cidr, "/32") && !strcontains(var.developer_ipv4_cidr, ":")
    error_message = "Provide the existing IPv4 /32 ingress CIDR, not a new address."
  }
}
