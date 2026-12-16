//! Shared model and logic for the document intake Lambdas.
//! - `model`: document record, statuses, extracted invoice fields
//! - `validate`: arithmetic and date checks on what the model extracted
//! - `extract`: the field extractor (Bedrock Converse with one tool; any local model behind the same call)
//! - `store`: DynamoDB access (single table, idempotency keys, conditional status changes)
//! - `webhook`: HMAC-SHA256 signatures for outgoing webhooks
pub mod extract;
pub mod model;
pub mod store;
pub mod validate;
pub mod webhook;

/// AWS config from the environment. AWS_ENDPOINT_URL (Floci locally) is honored by the SDK itself.
pub async fn aws() -> aws_config::SdkConfig {
    aws_config::load_from_env().await
}
