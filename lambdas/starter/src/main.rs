//! SQS consumer of S3 "object created" notifications. For each upload: move the document from
//! awaiting_upload to processing (conditional, so a repeated notification does nothing) and start
//! the workflow with the document id as the execution name (Step Functions rejects a second start).
//! Failed records are returned as batch item failures: only they are retried, then dead-lettered.
use aws_lambda_events::{
    event::{s3::S3Event, sqs::SqsEvent},
    sqs::{BatchItemFailure, SqsBatchResponse},
};
use intake::{model::Status, store};
use lambda_runtime::{Error, LambdaEvent, run, service_fn};
use serde_json::json;

struct Ctx {
    db: aws_sdk_dynamodb::Client,
    sfn: aws_sdk_sfn::Client,
    machine: String,
}

async fn start(ctx: &Ctx, bucket: &str, key: &str) -> anyhow::Result<()> {
    let key = key.replace('+', " ");
    let mut parts = key.splitn(3, '/');
    let (Some(tenant), Some(id), Some(_)) = (parts.next(), parts.next(), parts.next()) else {
        tracing::warn!(key, "object key is not tenant/id/name; ignored");
        return Ok(());
    };
    let moved = store::transition(
        &ctx.db,
        tenant,
        id,
        &[Status::AwaitingUpload],
        Status::Processing,
        vec![],
    )
    .await?;
    if !moved {
        tracing::info!(
            id,
            "already processing or done; repeated notification ignored"
        );
        return Ok(());
    }
    let input = json!({"tenant": tenant, "document_id": id, "bucket": bucket, "key": key});
    match ctx
        .sfn
        .start_execution()
        .state_machine_arn(&ctx.machine)
        .name(id)
        .input(input.to_string())
        .send()
        .await
    {
        Ok(_) => Ok(()),
        Err(e)
            if e.as_service_error()
                .is_some_and(|x| x.is_execution_already_exists()) =>
        {
            Ok(())
        }
        Err(e) => {
            // Put the document back so the redelivered message can start it.
            store::transition(
                &ctx.db,
                tenant,
                id,
                &[Status::Processing],
                Status::AwaitingUpload,
                vec![],
            )
            .await?;
            Err(e.into())
        }
    }
}

async fn handle(ctx: &Ctx, event: LambdaEvent<SqsEvent>) -> Result<SqsBatchResponse, Error> {
    let mut failures = Vec::new();
    for record in event.payload.records {
        let id = record.message_id.clone().unwrap_or_default();
        let result: anyhow::Result<()> = async {
            let s3: S3Event = serde_json::from_str(record.body.as_deref().unwrap_or("{}"))?;
            for r in s3.records {
                let bucket = r.s3.bucket.name.unwrap_or_default();
                let key = r.s3.object.key.unwrap_or_default();
                start(ctx, &bucket, &key).await?;
            }
            Ok(())
        }
        .await;
        if let Err(e) = result {
            tracing::error!(message = %id, error = %e, "record failed; it will be retried");
            let mut f = BatchItemFailure::default();
            f.item_identifier = id;
            failures.push(f);
        }
    }
    let mut resp = SqsBatchResponse::default();
    resp.batch_item_failures = failures;
    Ok(resp)
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    let ctx = Ctx {
        db: aws_sdk_dynamodb::Client::new(&cfg),
        sfn: aws_sdk_sfn::Client::new(&cfg),
        machine: std::env::var("STATE_MACHINE_ARN")?,
    };
    let ctx = &ctx;
    run(service_fn(move |e| handle(ctx, e))).await
}
