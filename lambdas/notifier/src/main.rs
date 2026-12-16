//! EventBridge target for DocumentProcessed: POSTs the result to the tenant's webhook, signed with
//! HMAC-SHA256 (X-Intake-Signature). A non-2xx answer fails the invocation; EventBridge retries
//! with backoff and finally sends the event to the rule's dead-letter queue.
use std::time::Duration;

use chrono::Utc;
use intake::{store, webhook};
use lambda_runtime::{Error, LambdaEvent, run, service_fn};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct Event {
    id: String,
    detail: Value,
}

struct Ctx {
    db: aws_sdk_dynamodb::Client,
    http: reqwest::Client,
}

async fn handle(ctx: &Ctx, event: LambdaEvent<Event>) -> Result<(), Error> {
    let e = event.payload;
    let tenant = e.detail["tenant"].as_str().ok_or("event without tenant")?;
    let Some((url, secret)) = store::webhook(&ctx.db, tenant).await? else {
        tracing::info!(tenant, "no webhook registered");
        return Ok(());
    };
    let body =
        serde_json::json!({"event_id": e.id, "type": "document.processed", "data": e.detail})
            .to_string();
    let sig = webhook::sign(&secret, Utc::now().timestamp(), &body);
    let resp = ctx
        .http
        .post(&url)
        .header("content-type", "application/json")
        .header("x-intake-signature", sig)
        // The event id lets receivers drop a retried delivery they already handled.
        .header("x-intake-event-id", &e.id)
        .body(body)
        .send()
        .await?;
    if !resp.status().is_success() {
        return Err(format!("webhook answered {}", resp.status()).into());
    }
    Ok(())
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let ctx = Ctx {
        db: aws_sdk_dynamodb::Client::new(&cfg),
        http: reqwest::Client::builder()
            .timeout(Duration::from_secs(10))
            .build()?,
    };
    let ctx = &ctx;
    run(service_fn(move |e| handle(ctx, e))).await
}
