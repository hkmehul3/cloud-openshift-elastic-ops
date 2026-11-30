output "vpc_id" {
  value = aws_vpc.platform.id
}

output "es_snapshot_bucket" {
  value = aws_s3_bucket.es_snapshots.bucket
}

output "es_snapshot_role_arn" {
  value = aws_iam_role.es_snapshot_role.arn
}
