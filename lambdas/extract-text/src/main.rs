//! Workflow step 1: PDF from S3 to text. A PDF with no text layer (a scan) fails with NoText,
//! which the workflow routes to needs_review instead of sending empty text to the model.
use intake::model::Job;
use lambda_runtime::{Error, LambdaEvent, run, service_fn};

const MAX_BYTES: i64 = 10 * 1024 * 1024;

async fn handle(s3: &aws_sdk_s3::Client, event: LambdaEvent<Job>) -> Result<Job, Error> {
    let mut job = event.payload;
    let obj = s3
        .get_object()
        .bucket(&job.bucket)
        .key(&job.key)
        .send()
        .await?;
    if obj.content_length().unwrap_or(0) > MAX_BYTES {
        return Err("TooLarge: PDFs are limited to 10 MB".into());
    }
    let bytes = obj.body.collect().await?.into_bytes();
    let text = pdf_extract::extract_text_from_mem(&bytes).map_err(|e| format!("NotAPdf: {e}"))?;
    let text: String = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if text.len() < 20 {
        return Err("NoText: no text layer (scanned document?)".into());
    }
    job.text = Some(text.chars().take(20_000).collect());
    Ok(job)
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let s3 = aws_sdk_s3::Client::from_conf(
        aws_sdk_s3::config::Builder::from(&cfg)
            .force_path_style(true)
            .build(),
    );
    let s3 = &s3;
    run(service_fn(move |e| handle(s3, e))).await
}
