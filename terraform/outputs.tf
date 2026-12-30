output "bucket" {
  description = "Upload CSV files to incoming/ in this bucket"
  value       = aws_s3_bucket.files.bucket
}

output "table" {
  description = "DynamoDB table that holds the orders"
  value       = aws_dynamodb_table.orders.name
}

output "log_group" {
  description = "Lambda logs"
  value       = aws_cloudwatch_log_group.processor.name
}

output "failed_queue_url" {
  description = "Queue holding events for files that failed every retry"
  value       = aws_sqs_queue.failed.url
}
