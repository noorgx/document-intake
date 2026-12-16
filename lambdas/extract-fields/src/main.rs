//! Workflow step 2: text to invoice fields with the model (Bedrock Converse, one tool).
//! A model or schema error fails the step; the workflow retries it with backoff.
use intake::{extract, model::Job};
use lambda_runtime::{Error, LambdaEvent, run, service_fn};

async fn handle(
    br: &aws_sdk_bedrockruntime::Client,
    model: &str,
    event: LambdaEvent<Job>,
) -> Result<Job, Error> {
    let mut job = event.payload;
    let text = job.text.take().ok_or("NoText: extract-text did not run")?;
    let x = extract::extract(br, model, &text)
        .await
        .map_err(|e| format!("ModelError: {e:#}"))?;
    job.fields = Some(x.fields);
    job.model = Some(model.to_string());
    job.input_tokens = x.input_tokens;
    job.output_tokens = x.output_tokens;
    Ok(job)
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let br = aws_sdk_bedrockruntime::Client::new(&cfg);
    let model =
        std::env::var("MODEL_ID").unwrap_or_else(|_| "us.anthropic.claude-haiku-5-5".into());
    let (br, model) = (&br, model.as_str());
    run(service_fn(move |e| handle(br, model, e))).await
}
