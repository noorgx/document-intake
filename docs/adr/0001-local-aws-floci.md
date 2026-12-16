# 0001. Local AWS: Floci, not LocalStack

Date: 2026-12-16. Status: accepted.

## Context
The stack is Lambda (Rust, provided.al2023), API Gateway HTTP API with a Cognito JWT authorizer, SQS, S3 notifications, DynamoDB, Step Functions, EventBridge and Bedrock. It has to run end to end with no AWS account.

## Options (checked December 2026)
| Option | Result |
|---|---|
| LocalStack | Since March 2026 it needs an account and token; the free plan is non-commercial and lacks API Gateway v2, Cognito, Pipes and Bedrock |
| moto + Step Functions Local + DynamoDB Local | Step Functions Local is unsupported, and moto does not run state machines by default |
| **Floci** (MIT, no account) | Lambda in Docker, API Gateway v2 with JWT authorizers, Cognito with JWKS, Step Functions ASL, EventBridge, and Bedrock Converse proxied to an OpenAI-compatible server |

## Decision
Floci, deployed by `scripts/deploy_local.sh` with the AWS CLI. The resources and the state machine definition are the ones Terraform uses.

## Gaps found and handled
- The JWT issuer policy refuses an HTTP issuer named `localhost`: `FLOCI_BASE_URL=http://127.0.0.1:4566` plus `FLOCI_SECURITY_ALLOW_PRIVATE_JWT_TARGETS`.
- Lambda containers reach Floci through the Docker host, so presigned upload URLs are signed for `PUBLIC_S3_ENDPOINT` (unset on AWS).
- The Bedrock proxy cannot pass model options. A 30-line local shim adds `reasoning_effort: none` so the local qwen3.5 does not think until it runs out of tokens. Production calls Claude on Bedrock directly.
