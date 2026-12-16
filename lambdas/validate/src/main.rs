//! Workflow step 3: arithmetic and date checks; the problems decide extracted vs needs_review.
use intake::{model::Job, validate};
use lambda_runtime::{Error, LambdaEvent, run, service_fn};

async fn handle(event: LambdaEvent<Job>) -> Result<Job, Error> {
    let mut job = event.payload;
    job.problems = match &job.fields {
        Some(f) => validate::problems(f),
        None => vec!["no fields extracted".into()],
    };
    Ok(job)
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    run(service_fn(handle)).await
}
