terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Environment = var.environment
      ManagedBy   = "Terraform"
      Project     = "cloud-openshift-elastic-ops"
      CostCenter  = var.cost_center
    }
  }
}

# --- Networking (VPC, Private Subnets, Security Group) ---
resource "aws_vpc" "platform" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = "${var.project_prefix}-vpc" }
}

resource "aws_subnet" "private" {
  count             = length(var.private_subnet_cidrs)
  vpc_id            = aws_vpc.platform.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = var.availability_zones[count.index]
  tags              = { Name = "${var.project_prefix}-private-${count.index}" }
}

resource "aws_security_group" "elasticsearch" {
  name        = "${var.project_prefix}-es-sg"
  description = "Restrict Elasticsearch HTTP (9200) and transport (9300) to VPC internal CIDR only"
  vpc_id      = aws_vpc.platform.id

  ingress {
    description = "Elasticsearch REST API from internal platform"
    from_port   = 9200
    to_port     = 9200
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  ingress {
    description = "Elasticsearch inter-node transport"
    from_port   = 9300
    to_port     = 9300
    protocol    = "tcp"
    self        = true
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# --- Storage (Encrypted S3 Snapshot Repository + Lifecycle Cost Optimization) ---
resource "aws_s3_bucket" "es_snapshots" {
  bucket = "${var.project_prefix}-es-snapshots-${var.environment}"
}

resource "aws_s3_bucket_public_access_block" "es_snapshots" {
  bucket                  = aws_s3_bucket.es_snapshots.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "es_snapshots" {
  bucket = aws_s3_bucket.es_snapshots.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "es_snapshots" {
  bucket = aws_s3_bucket.es_snapshots.id
  rule {
    id     = "snapshot-tiering-and-expiry"
    status = "Enabled"
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    transition {
      days          = 90
      storage_class = "GLACIER_IR"
    }
    expiration {
      days = 365
    }
  }
}

# --- IAM (Least-Privilege Role for Elasticsearch Snapshot Repository) ---
resource "aws_iam_role" "es_snapshot_role" {
  name = "${var.project_prefix}-es-snapshot-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "es_snapshot_policy" {
  name = "${var.project_prefix}-es-snapshot-s3-policy"
  role = aws_iam_role.es_snapshot_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [aws_s3_bucket.es_snapshots.arn]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = ["${aws_s3_bucket.es_snapshots.arn}/*"]
      }
    ]
  })
}

# --- Monitoring & Cost Optimization (CloudWatch Alarm + Monthly Budget) ---
resource "aws_cloudwatch_metric_alarm" "high_cpu" {
  alarm_name          = "${var.project_prefix}-es-high-cpu"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/EC2"
  period              = 300
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "Triggers when platform/Elasticsearch node CPU exceeds 80% for 10 minutes"
}

resource "aws_budgets_budget" "monthly_platform_cap" {
  name         = "${var.project_prefix}-monthly-budget"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
}
