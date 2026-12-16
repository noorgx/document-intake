//! HTTP API (API Gateway HTTP API with a Cognito JWT authorizer). The tenant is the token's
//! `custom:tenant` claim (or `sub`), never a request parameter.
//!   POST /documents      {filename}   -> 201 {id, upload_url} (Idempotency-Key header honored)
//!   GET  /documents/{id}              -> status, fields, problems
//!   PUT  /webhook        {url, secret}
use std::time::Duration;

use aws_sdk_dynamodb::types::AttributeValue;
use aws_sdk_s3::presigning::PresigningConfig;
use intake::store;
use lambda_http::{Body, Error, Request, RequestExt, Response, run, service_fn};
use serde::Deserialize;
use serde_json::{Value, json};

struct Ctx {
    db: aws_sdk_dynamodb::Client,
    s3: aws_sdk_s3::Client,
    bucket: String,
}

fn reply(status: u16, body: Value) -> Result<Response<Body>, Error> {
    let problem = status >= 400;
    Ok(Response::builder()
        .status(status)
        .header(
            "content-type",
            if problem {
                "application/problem+json"
            } else {
                "application/json"
            },
        )
        .body(Body::Text(body.to_string()))?)
}

fn problem(status: u16, title: &str) -> Result<Response<Body>, Error> {
    reply(
        status,
        json!({"type": "about:blank", "title": title, "status": status}),
    )
}

fn tenant(req: &Request) -> Option<String> {
    let ctx = req.request_context_ref()?;
    let claims = match ctx {
        lambda_http::request::RequestContext::ApiGatewayV2(c) => {
            c.authorizer.as_ref()?.jwt.as_ref()?.claims.clone()
        }
        _ => return None,
    };
    claims
        .get("custom:tenant")
        .or_else(|| claims.get("sub"))
        .cloned()
}

#[derive(Deserialize)]
struct NewDoc {
    filename: String,
}

#[derive(Deserialize)]
struct Hook {
    url: String,
    secret: String,
}

fn safe_name(name: &str) -> Option<String> {
    let n: String = name
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_'))
        .collect();
    (n.to_lowercase().ends_with(".pdf") && n.len() <= 120).then_some(n)
}

fn attr(item: &std::collections::HashMap<String, AttributeValue>, k: &str) -> Value {
    match item.get(k) {
        Some(AttributeValue::S(s)) => serde_json::from_str::<Value>(s)
            .ok()
            .filter(|v| v.is_object() || v.is_array())
            .unwrap_or(json!(s)),
        Some(AttributeValue::N(n)) => n.parse::<f64>().map(|f| json!(f)).unwrap_or(Value::Null),
        _ => Value::Null,
    }
}

async fn handle(ctx: &Ctx, req: Request) -> Result<Response<Body>, Error> {
    let Some(tenant) = tenant(&req) else {
        return problem(401, "missing or invalid token");
    };
    let path = req.uri().path().trim_end_matches('/').to_string();
    let method = req.method().as_str().to_string();
    match (
        method.as_str(),
        path.split('/')
            .filter(|p| !p.is_empty())
            .collect::<Vec<_>>()
            .as_slice(),
    ) {
        ("POST", ["documents"]) => {
            let Ok(body) = serde_json::from_slice::<NewDoc>(req.body()) else {
                return problem(422, "body must be {\"filename\": \"...pdf\"}");
            };
            let Some(name) = safe_name(&body.filename) else {
                return problem(422, "filename must be a .pdf, letters, digits, . - _");
            };
            let id = uuid::Uuid::now_v7().to_string();
            let key = format!("{tenant}/{id}/{name}");
            let idem = req
                .headers()
                .get("idempotency-key")
                .and_then(|v| v.to_str().ok());
            let (id, created) =
                store::create_document(&ctx.db, &tenant, &id, &key, &name, idem).await?;
            let key = if created {
                key
            } else {
                let item = store::get_document(&ctx.db, &tenant, &id)
                    .await?
                    .unwrap_or_default();
                item.get("s3_key")
                    .and_then(|v| v.as_s().ok())
                    .cloned()
                    .unwrap_or(key)
            };
            let presigned = ctx
                .s3
                .put_object()
                .bucket(&ctx.bucket)
                .key(&key)
                .content_type("application/pdf")
                .presigned(PresigningConfig::expires_in(Duration::from_secs(900))?)
                .await?;
            reply(
                if created { 201 } else { 200 },
                json!({"id": id, "upload_url": presigned.uri(), "expires_in": 900}),
            )
        }
        ("GET", ["documents"]) => {
            let q = req.query_string_parameters();
            let limit = q
                .first("limit")
                .and_then(|l| l.parse::<i32>().ok())
                .unwrap_or(50)
                .clamp(1, 100);
            let items = store::list_documents(&ctx.db, &tenant, limit, q.first("after")).await?;
            let docs: Vec<Value> = items
                .iter()
                .map(|item| {
                    let id = attr(item, "SK").as_str().unwrap_or("").trim_start_matches("DOC#").to_string();
                    json!({
                        "id": id, "status": attr(item, "status"), "filename": attr(item, "filename"),
                        "vendor": attr(item, "fields").get("vendor_name").cloned().unwrap_or(Value::Null),
                        "total": attr(item, "fields").get("total").cloned().unwrap_or(Value::Null),
                        "currency": attr(item, "fields").get("currency").cloned().unwrap_or(Value::Null),
                        "problems": attr(item, "problems"), "created_at": attr(item, "created_at"), "updated_at": attr(item, "updated_at"),
                    })
                })
                .collect();
            let next = if docs.len() as i32 == limit {
                docs.last()
                    .and_then(|d| d["id"].as_str())
                    .map(str::to_string)
            } else {
                None
            };
            reply(200, json!({"documents": docs, "next": next}))
        }
        ("GET", ["documents", id]) => match store::get_document(&ctx.db, &tenant, id).await? {
            None => problem(404, "document not found"),
            Some(item) => reply(
                200,
                json!({
                    "id": id, "status": attr(&item, "status"), "filename": attr(&item, "filename"),
                    "fields": attr(&item, "fields"), "problems": attr(&item, "problems"),
                    "model": attr(&item, "model"), "created_at": attr(&item, "created_at"), "updated_at": attr(&item, "updated_at"),
                    "input_tokens": attr(&item, "input_tokens"), "output_tokens": attr(&item, "output_tokens"),
                }),
            ),
        },
        ("PUT", ["webhook"]) => {
            let Ok(h) = serde_json::from_slice::<Hook>(req.body()) else {
                return problem(422, "body must be {\"url\", \"secret\"}");
            };
            if !(h.url.starts_with("https://") || h.url.starts_with("http://"))
                || h.secret.len() < 16
            {
                return problem(422, "url must be http(s); secret at least 16 characters");
            }
            store::put_webhook(&ctx.db, &tenant, &h.url, &h.secret).await?;
            reply(200, json!({"url": h.url}))
        }
        _ => problem(404, "no such route"),
    }
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing_subscriber::fmt().json().without_time().init();
    let cfg = intake::aws().await;
    // Upload URLs are signed for the address the client uses. On AWS that is S3 itself; locally the
    // Lambda reaches the emulator through the Docker host, but the caller uses PUBLIC_S3_ENDPOINT.
    let mut s3cfg = aws_sdk_s3::config::Builder::from(&cfg).force_path_style(true);
    if let Ok(public) = std::env::var("PUBLIC_S3_ENDPOINT") {
        s3cfg = s3cfg.endpoint_url(public);
    }
    let s3 = aws_sdk_s3::Client::from_conf(s3cfg.build());
    let ctx = Ctx {
        db: aws_sdk_dynamodb::Client::new(&cfg),
        s3,
        bucket: std::env::var("BUCKET")?,
    };
    let ctx = &ctx;
    run(service_fn(move |req| handle(ctx, req))).await
}
