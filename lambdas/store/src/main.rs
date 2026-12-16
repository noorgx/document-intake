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

async fn handle(ctx: &Ctx, event: LambdaEvent<serde_json::Value>) -> Result<serde_json::Value, Error> {
    let v = event.payload;
    // A failed branch arrives with an "error" object from the workflow's Catch.
    let failed = v.get("error").cloned();
    let job: Job = serde_json::from_value(v.get("job").cloned().unwrap_or(v.clone()))?;
    let (status, problems) = match &failed {
        Some(e) => (Status::Failed, vec![format!("{}: {}", e["Error"].as_str().unwrap_or("Error"), e["Cause"].as_str().unwrap_or("").chars().take(300).collect::<String>())]),
        None if job.problems.is_empty() => (Status::Extracted, vec![]),
        None => (Status::NeedsReview, job.problems.clone()),
    };
    let mut extra = vec![
        ("problems", AttributeValue::S(serde_json::to_string(&problems)?)),
        ("input_tokens", AttributeValue::N(job.input_tokens.to_string())),
        ("output_tokens", AttributeValue::N(job.output_tokens.to_string())),
    ];
    if let Some(f) = &job.fields {
        extra.push(("fields", store::fields_attr(f)));
    }
    if let Some(m) = &job.model {
        extra.push(("model", AttributeValue::S(m.clone())));
    }
    let moved = store::transition(&ctx.db, &job.tenant, &job.document_id, &[Status::Processing], status, extra).await?;
    if moved {
        let detail = json!({"tenant": job.tenant, "document_id": job.document_id, "status": status, "problems": problems, "fields": job.fields});
        ctx.eb
            .put_events()
            .entries(PutEventsRequestEntry::builder().event_bus_name(&ctx.bus).source("document-intake").detail_type("DocumentProcessed").detail(detail.to_string()).build())
            .send()
            .await?;
    }
    Ok(json!({"document_id": job.document_id, "status": status, "stored": moved}))
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let ctx = Ctx { db: aws_sdk_dynamodb::Client::new(&cfg), eb: aws_sdk_eventbridge::Client::new(&cfg), bus: std::env::var("EVENT_BUS").unwrap_or_else(|_| "default".into()) };
    let ctx = &ctx;
    run(service_fn(move |e| handle(ctx, e))).await
}
