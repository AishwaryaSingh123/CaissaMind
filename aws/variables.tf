variable "aws_region" {
  description = "AWS region for CaissaMinds infrastructure."
  type        = string
  default     = "ap-south-1"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "prod"
}

variable "vpc_cidr" {
  description = "CIDR block for the CaissaMinds VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "db_username" {
  description = "Master username for RDS PostgreSQL 17."
  type        = string
  default     = "caissaminds"
}

variable "db_password" {
  description = "Master password for RDS PostgreSQL 17 (pass via TF_VAR_db_password or Secrets Manager)."
  type        = string
  sensitive   = true
}

variable "rds_instance_class" {
  description = "Instance class for RDS PostgreSQL 17."
  type        = string
  default     = "db.t4g.medium"
}

variable "redis_node_type" {
  description = "Node type for ElastiCache Redis 7."
  type        = string
  default     = "cache.t4g.small"
}

variable "eks_version" {
  description = "Kubernetes minor version for EKS."
  type        = string
  default     = "1.31"
}
