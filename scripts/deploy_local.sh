#!/bin/sh
# Deploys the whole stack to the local AWS emulator (Floci) with the AWS CLI: the same resources
# deploy/terraform creates on AWS. Needs dist/<name>.zip (scripts/build_lambdas.sh).
# Usage: sh scripts/deploy_local.sh   (prints API_URL, POOL_ID, CLIENT_ID at the end)
set -eu
export MSYS_NO_PATHCONV=1
export AWS_ENDPOINT_URL=${AWS_ENDPOINT_URL:-http://127.0.0.1:4566} AWS_DEFAULT_REGION=us-east-1 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_PAGER=""
cd "$(dirname "$0")/.."
ACCOUNT=000000000000
REGION=us-east-1
BUCKET=intake-docs
TABLE=intake
# Lambda containers reach the emulator through the Docker host.
INNER_ENDPOINT=${INNER_ENDPOINT:-http://host.docker.internal:4566}
ROLE=arn:aws:iam::$ACCOUNT:role/intake-lambda

aws iam create-role --role-name intake-lambda --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null 2>&1 || true

# --- storage, queues, table ---
aws s3api create-bucket --bucket $BUCKET >/dev/null 2>&1 || true
DLQ_URL=$(aws sqs create-queue --queue-name intake-uploads-dlq --query QueueUrl --output text)
DLQ_ARN=$(aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
Q_URL=$(aws sqs create-queue --queue-name intake-uploads --attributes "{\"VisibilityTimeout\":\"60\",\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}" --query QueueUrl --output text)
Q_ARN=$(aws sqs get-queue-attributes --queue-url "$Q_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
HOOK_DLQ_URL=$(aws sqs create-queue --queue-name intake-webhooks-dlq --query QueueUrl --output text)
HOOK_DLQ_ARN=$(aws sqs get-queue-attributes --queue-url "$HOOK_DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws s3api put-bucket-notification-configuration --bucket $BUCKET --notification-configuration "{\"QueueConfigurations\":[{\"QueueArn\":\"$Q_ARN\",\"Events\":[\"s3:ObjectCreated:*\"],\"Filter\":{\"Key\":{\"FilterRules\":[{\"Name\":\"suffix\",\"Value\":\".pdf\"}]}}}]}"
aws dynamodb create-table --table-name $TABLE --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=PK,AttributeType=S AttributeName=SK,AttributeType=S \
  --key-schema AttributeName=PK,KeyType=HASH AttributeName=SK,KeyType=RANGE >/dev/null 2>&1 || true
aws dynamodb update-time-to-live --table-name $TABLE --time-to-live-specification Enabled=true,AttributeName=expires_at >/dev/null 2>&1 || true

# --- functions ---
ENV_COMMON="AWS_ENDPOINT_URL=$INNER_ENDPOINT,TABLE=$TABLE,BUCKET=$BUCKET,EVENT_BUS=default,MODEL_ID=us.anthropic.claude-haiku-5-5,RUST_LOG=info"
deploy_fn() {
  name=$1; timeout=$2; extra=${3:-}
  zip=dist/$name.zip
  aws lambda delete-function --function-name "intake-$name" >/dev/null 2>&1 || true
  aws lambda create-function --function-name "intake-$name" --runtime provided.al2023 --handler bootstrap --architectures x86_64 \
    --role $ROLE --zip-file "fileb://$zip" --timeout "$timeout" --memory-size 256 \
    --environment "Variables={$ENV_COMMON$extra}" >/dev/null
  echo "arn:aws:lambda:$REGION:$ACCOUNT:function:intake-$name"
}
EXTRACT_TEXT=$(deploy_fn extract-text 30)
EXTRACT_FIELDS=$(deploy_fn extract-fields 120)
VALIDATE=$(deploy_fn validate 10)
STORE=$(deploy_fn store 30)

# --- workflow ---
sed -e "s|\${extract_text_arn}|$EXTRACT_TEXT|; s|\${extract_fields_arn}|$EXTRACT_FIELDS|; s|\${validate_arn}|$VALIDATE|; s|\${store_arn}|$STORE|" infra/statemachine.asl.json > dist/statemachine.json
SM_ARN=$(aws stepfunctions list-state-machines --query "stateMachines[?name=='intake'].stateMachineArn" --output text)
if [ -n "$SM_ARN" ] && [ "$SM_ARN" != "None" ]; then
  aws stepfunctions update-state-machine --state-machine-arn "$SM_ARN" --definition file://dist/statemachine.json >/dev/null
else
  SM_ARN=$(aws stepfunctions create-state-machine --name intake --role-arn $ROLE --definition file://dist/statemachine.json --query stateMachineArn --output text)
fi

STARTER=$(deploy_fn starter 30 ",STATE_MACHINE_ARN=$SM_ARN")
aws lambda create-event-source-mapping --function-name intake-starter --event-source-arn "$Q_ARN" --batch-size 10 \
  --function-response-types ReportBatchItemFailures >/dev/null

# --- webhooks: EventBridge rule -> notifier, retries then a DLQ ---
NOTIFIER=$(deploy_fn notifier 15)
aws events put-rule --name intake-processed --event-pattern '{"source":["document-intake"],"detail-type":["DocumentProcessed"]}' >/dev/null
aws events put-targets --rule intake-processed --targets "[{\"Id\":\"notifier\",\"Arn\":\"$NOTIFIER\",\"RetryPolicy\":{\"MaximumRetryAttempts\":8,\"MaximumEventAgeInSeconds\":3600},\"DeadLetterConfig\":{\"Arn\":\"$HOOK_DLQ_ARN\"}}]" >/dev/null

# --- auth: Cognito user pool, JWT authorizer on the HTTP API ---
POOL_ID=$(aws cognito-idp create-user-pool --pool-name intake-users --schema Name=tenant,AttributeDataType=String,Mutable=true --query UserPool.Id --output text)
CLIENT_ID=$(aws cognito-idp create-user-pool-client --user-pool-id "$POOL_ID" --client-name intake-api --explicit-auth-flows ALLOW_USER_PASSWORD_AUTH ALLOW_REFRESH_TOKEN_AUTH --query UserPoolClient.ClientId --output text)
API_FN=$(deploy_fn api 15 ",PUBLIC_S3_ENDPOINT=http://127.0.0.1:4566")
API_ID=$(aws apigatewayv2 create-api --name intake-api --protocol-type HTTP --cors-configuration '{"AllowOrigins":["http://localhost:5191"],"AllowMethods":["GET","POST","PUT"],"AllowHeaders":["authorization","content-type","idempotency-key"],"MaxAge":600}' --query ApiId --output text)
ISSUER="$AWS_ENDPOINT_URL/$POOL_ID"
AUTH_ID=$(aws apigatewayv2 create-authorizer --api-id "$API_ID" --name cognito --authorizer-type JWT --identity-source '$request.header.Authorization' \
  --jwt-configuration "Audience=$CLIENT_ID,Issuer=$ISSUER" --query AuthorizerId --output text)
INTEG_ID=$(aws apigatewayv2 create-integration --api-id "$API_ID" --integration-type AWS_PROXY --integration-uri "$API_FN" --payload-format-version 2.0 --query IntegrationId --output text)
for route in "POST /documents" "GET /documents" "GET /documents/{id}" "PUT /webhook"; do
  aws apigatewayv2 create-route --api-id "$API_ID" --route-key "$route" --target "integrations/$INTEG_ID" --authorization-type JWT --authorizer-id "$AUTH_ID" >/dev/null
done
aws apigatewayv2 create-stage --api-id "$API_ID" --stage-name '$default' --auto-deploy >/dev/null

cat > dist/local.env <<EOF
API_URL='$AWS_ENDPOINT_URL/restapis/$API_ID/\$default/_user_request_'
API_ID=$API_ID
POOL_ID=$POOL_ID
CLIENT_ID=$CLIENT_ID
QUEUE_URL=$Q_URL
DLQ_URL=$DLQ_URL
HOOK_DLQ_URL=$HOOK_DLQ_URL
STATE_MACHINE_ARN=$SM_ARN
BUCKET=$BUCKET
TABLE=$TABLE
EOF
cat dist/local.env
# The review UI (web/) reads these at build and dev time.
cat > web/.env.local <<EOF2
VITE_API_URL=$AWS_ENDPOINT_URL/restapis/$API_ID/\\\$default/_user_request_
VITE_COGNITO_ENDPOINT=$AWS_ENDPOINT_URL
VITE_CLIENT_ID=$CLIENT_ID
EOF2
