# Run with: terraform test   (AWS is mocked, so no account is needed)
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:us-east-1:123456789012:function:test" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/test" }
  }
  mock_resource "aws_sqs_queue" {
    defaults = { arn = "arn:aws:sqs:us-east-1:123456789012:test" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::test" }
  }
}

run "pipeline_is_wired_safely" {
  assert {
    condition     = aws_s3_bucket_notification.files.lambda_function[0].filter_prefix == "incoming/"
    error_message = "Only incoming/ may trigger Lambda, or rejected files would loop forever."
  }

  assert {
    condition     = aws_lambda_function_event_invoke_config.processor.destination_config[0].on_failure[0].destination == aws_sqs_queue.failed.arn
    error_message = "Failed files must reach the SQS queue."
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.files.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false"
    error_message = "The bucket must refuse plain HTTP."
  }

  assert {
    condition     = !strcontains(aws_iam_role_policy.processor.policy, "\"Resource\":\"*\"")
    error_message = "The Lambda role must not have access to every resource."
  }
}
