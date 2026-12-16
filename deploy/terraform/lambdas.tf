locals {
  # Built from the name: the starter needs it and the state machine needs the Lambdas (no cycle).
  state_machine_arn = "arn:aws:states:${var.region}:${data.aws_caller_identity.me.account_id}:stateMachine:intake-${var.env}"
  # name => timeout seconds, memory MB
  functions = {
    api            = { timeout = 15, memory = 256 }
    starter        = { timeout = 30, memory = 256 }
    extract-text   = { timeout = 30, memory = 512 }
    extract-fields = { timeout = 120, memory = 256 }
    validate       = { timeout = 10, memory = 128 }
    store          = { timeout = 30, memory = 256 }
    notifier       = { timeout = 15, memory = 128 }
  }
  env = {
    TABLE     = aws_dynamodb_table.intake.name
    BUCKET    = aws_s3_bucket.docs.bucket
    EVENT_BUS = "default"
    MODEL_ID  = var.model_id
    RUST_LOG  = "info"
  }
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fn" {
  for_each           = local.functions
  name               = "intake-${each.key}-${var.env}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "basic" {
  for_each   = local.functions
  role       = aws_iam_role.fn[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy_attachment" "xray" {
  for_each   = local.functions
  role       = aws_iam_role.fn[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess"
}

# Least privilege: each function gets only the calls it makes.
locals {
  table_rw = { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.intake.arn }
  policies = {
    api            = [local.table_rw, { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.docs.arn}/*" }]
    starter        = [local.table_rw, { Effect = "Allow", Action = ["states:StartExecution"], Resource = local.state_machine_arn }, { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], Resource = aws_sqs_queue.uploads.arn }]
    extract-text   = [{ Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.docs.arn}/*" }]
    extract-fields = [{ Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:Converse"], Resource = ["arn:aws:bedrock:*:${data.aws_caller_identity.me.account_id}:inference-profile/${var.model_id}", "arn:aws:bedrock:*::foundation-model/*"] }]
    validate       = [{ Effect = "Allow", Action = ["logs:CreateLogStream"], Resource = "*" }]
    store          = [local.table_rw, { Effect = "Allow", Action = ["events:PutEvents"], Resource = "arn:aws:events:${var.region}:${data.aws_caller_identity.me.account_id}:event-bus/default" }]
    notifier       = [{ Effect = "Allow", Action = ["dynamodb:GetItem"], Resource = aws_dynamodb_table.intake.arn }]
  }
}

resource "aws_iam_role_policy" "fn" {
  for_each = local.policies
  role     = aws_iam_role.fn[each.key].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = each.value })
}

resource "aws_lambda_function" "fn" {
  for_each         = local.functions
  function_name    = "intake-${each.key}-${var.env}"
  role             = aws_iam_role.fn[each.key].arn
  runtime          = "provided.al2023"
  handler          = "bootstrap"
  architectures    = ["arm64"]
  filename         = "${var.dist_dir}/${each.key}.zip"
  source_code_hash = filebase64sha256("${var.dist_dir}/${each.key}.zip")
  timeout          = each.value.timeout
  memory_size      = each.value.memory
  tracing_config { mode = "Active" }
  environment {
    variables = merge(local.env, each.key == "starter" ? { STATE_MACHINE_ARN = local.state_machine_arn } : {})
  }
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/intake-${each.key}-${var.env}"
  retention_in_days = 30
}

resource "aws_lambda_event_source_mapping" "uploads" {
  event_source_arn                   = aws_sqs_queue.uploads.arn
  function_name                      = aws_lambda_function.fn["starter"].arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]
}
