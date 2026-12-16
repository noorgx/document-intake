data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sfn" {
  name               = "intake-sfn-${var.env}"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
}

resource "aws_iam_role_policy" "sfn" {
  role = aws_iam_role.sfn.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = [for k in ["extract-text", "extract-fields", "validate", "store"] : aws_lambda_function.fn[k].arn] },
      { Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"], Resource = "*" },
    ]
  })
}

# Same definition the local deploy uses (infra/statemachine.asl.json).
resource "aws_sfn_state_machine" "intake" {
  name     = "intake-${var.env}"
  role_arn = aws_iam_role.sfn.arn
  definition = templatefile("${path.module}/../../infra/statemachine.asl.json", {
    extract_text_arn   = aws_lambda_function.fn["extract-text"].arn
    extract_fields_arn = aws_lambda_function.fn["extract-fields"].arn
    validate_arn       = aws_lambda_function.fn["validate"].arn
    store_arn          = aws_lambda_function.fn["store"].arn
  })
  tracing_configuration { enabled = true }
}

resource "aws_cloudwatch_event_rule" "processed" {
  name          = "intake-processed-${var.env}"
  event_pattern = jsonencode({ source = ["document-intake"], "detail-type" = ["DocumentProcessed"] })
}

resource "aws_cloudwatch_event_target" "notifier" {
  rule = aws_cloudwatch_event_rule.processed.name
  arn  = aws_lambda_function.fn["notifier"].arn
  retry_policy {
    maximum_retry_attempts       = 8
    maximum_event_age_in_seconds = 3600
  }
  dead_letter_config { arn = aws_sqs_queue.webhooks_dlq.arn }
}

resource "aws_lambda_permission" "events" {
  statement_id  = "events"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["notifier"].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.processed.arn
}
