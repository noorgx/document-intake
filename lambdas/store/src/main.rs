//! Workflow step 4: save the result (conditional on the document still processing, so a replayed
//! execution cannot overwrite a newer outcome) and publish DocumentProcessed on EventBridge.
use aws_sdk_dynamodb::types::AttributeValue;
use aws_sdk_eventbridge::types::PutEventsRequestEntry;
use intake::{
    model::{Job, Status},
    store,
};
use lambda_runtime::{Error, LambdaEvent, run, service_fn};
use serde_json::json;

struct Ctx {
    db: aws_sdk_dynamodb::Client,
    eb: aws_sdk_eventbridge::Client,
    bus: String,
}

async fn handle(
    ctx: &Ctx,
    event: LambdaEvent<serde_json::Value>,
) -> Result<serde_json::Value, Error> {
    let v = event.payload;
    // A failed branch arrives with an "error" object from the workflow's Catch.
    let failed = v.get("error").cloned();
    let job: Job = serde_json::from_value(v.get("job").cloned().unwrap_or(v.clone()))?;
    let (status, problems) = match &failed {
        Some(e) => (Status::Failed, vec![failure_reason(e)]),
        None if job.problems.is_empty() => (Status::Extracted, vec![]),
        None => (Status::NeedsReview, job.problems.clone()),
    };
    let mut extra = vec![
        (
            "problems",
            AttributeValue::S(serde_json::to_string(&problems)?),
        ),
        (
            "input_tokens",
            AttributeValue::N(job.input_tokens.to_string()),
        ),
        (
            "output_tokens",
            AttributeValue::N(job.output_tokens.to_string()),
        ),
    ];
    if let Some(f) = &job.fields {
        extra.push(("fields", store::fields_attr(f)));
    }
    if let Some(m) = &job.model {
        extra.push(("model", AttributeValue::S(m.clone())));
    }
    let moved = store::transition(
        &ctx.db,
        &job.tenant,
        &job.document_id,
        &[Status::Processing],
        status,
        extra,
    )
    .await?;
    if moved {
        let detail = json!({"tenant": job.tenant, "document_id": job.document_id, "status": status, "problems": problems, "fields": job.fields});
        ctx.eb
            .put_events()
            .entries(
                PutEventsRequestEntry::builder()
                    .event_bus_name(&ctx.bus)
                    .source("document-intake")
                    .detail_type("DocumentProcessed")
                    .detail(detail.to_string())
                    .build(),
            )
            .send()
            .await?;
    }
    Ok(json!({"document_id": job.document_id, "status": status, "stored": moved}))
}

/// A readable reason from the workflow's Catch object. Lambda puts the function's error in `Cause`
/// as JSON; its `errorType` is a Rust type path, so only `errorMessage` is kept.
fn failure_reason(e: &serde_json::Value) -> String {
    let cause = e["Cause"].as_str().unwrap_or("");
    let message = serde_json::from_str::<serde_json::Value>(cause)
        .ok()
        .and_then(|c| c["errorMessage"].as_str().map(str::to_string))
        .unwrap_or_else(|| cause.to_string());
    let kind = e["Error"]
        .as_str()
        .filter(|k| !k.contains("::"))
        .unwrap_or("Error");
    let text = if message.is_empty() {
        kind.to_string()
    } else {
        format!("{kind}: {message}")
    };
    text.chars().take(300).collect()
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let ctx = Ctx {
        db: aws_sdk_dynamodb::Client::new(&cfg),
        eb: aws_sdk_eventbridge::Client::new(&cfg),
        bus: std::env::var("EVENT_BUS").unwrap_or_else(|_| "default".into()),
    };
    let ctx = &ctx;
    run(service_fn(move |e| handle(ctx, e))).await
}

#[cfg(test)]
mod tests {
    use super::failure_reason;
    use serde_json::json;

    #[test]
    fn keeps_the_message_and_drops_the_rust_type_path() {
        let e = json!({"Error": "&alloc::boxed::Box<dyn core::error::Error>", "Cause": "{\"errorType\":\"&alloc::boxed::Box<dyn core::error::Error>\",\"errorMessage\":\"ModelError: Bedrock Converse failed: ModelTimeoutException\"}"});
        assert_eq!(
            failure_reason(&e),
            "Error: ModelError: Bedrock Converse failed: ModelTimeoutException"
        );
    }

    #[test]
    fn a_states_error_keeps_its_name() {
        let e = json!({"Error": "States.Timeout", "Cause": ""});
        assert_eq!(failure_reason(&e), "States.Timeout");
    }
}
