//! DynamoDB, single table:
//!   PK = TENANT#<tenant>  SK = DOC#<id>       the document (status, fields, problems, tokens)
//!   PK = TENANT#<tenant>  SK = IDEM#<key>     idempotency key -> document id (TTL 24 h)
//!   PK = TENANT#<tenant>  SK = HOOK           webhook URL and secret
//! Status changes are conditional, so a redelivered message cannot move a document backwards.
use std::collections::HashMap;

use anyhow::{Context, Result};
use aws_sdk_dynamodb::{Client, types::AttributeValue};
use chrono::Utc;

use crate::model::{InvoiceFields, Status};

pub fn table() -> String {
    std::env::var("TABLE").unwrap_or_else(|_| "intake".into())
}

fn s(v: impl Into<String>) -> AttributeValue {
    AttributeValue::S(v.into())
}

pub fn pk(tenant: &str) -> AttributeValue {
    s(format!("TENANT#{tenant}"))
}

/// Creates the document, or returns the existing id when this idempotency key was used before.
pub async fn create_document(
    db: &Client,
    tenant: &str,
    id: &str,
    key: &str,
    filename: &str,
    idem: Option<&str>,
) -> Result<(String, bool)> {
    if let Some(k) = idem {
        let put = db
            .put_item()
            .table_name(table())
            .item("PK", pk(tenant))
            .item("SK", s(format!("IDEM#{k}")))
            .item("document_id", s(id))
            .item(
                "expires_at",
                AttributeValue::N((Utc::now().timestamp() + 86_400).to_string()),
            )
            .condition_expression("attribute_not_exists(PK)")
            .send()
            .await;
        if let Err(e) = put {
            if e.as_service_error()
                .is_some_and(|x| x.is_conditional_check_failed_exception())
            {
                let got = db
                    .get_item()
                    .table_name(table())
                    .key("PK", pk(tenant))
                    .key("SK", s(format!("IDEM#{k}")))
                    .send()
                    .await?;
                let existing = got
                    .item()
                    .and_then(|i| i.get("document_id"))
                    .and_then(|v| v.as_s().ok())
                    .context("idempotency row without id")?;
                return Ok((existing.clone(), false));
            }
            return Err(e.into());
        }
    }
    db.put_item()
        .table_name(table())
        .item("PK", pk(tenant))
        .item("SK", s(format!("DOC#{id}")))
        .item("document_id", s(id))
        .item("status", s(Status::AwaitingUpload.as_str()))
        .item("s3_key", s(key))
        .item("filename", s(filename))
        .item("created_at", s(Utc::now().to_rfc3339()))
        .condition_expression("attribute_not_exists(PK)")
        .send()
        .await?;
    Ok((id.to_string(), true))
}

pub async fn get_document(
    db: &Client,
    tenant: &str,
    id: &str,
) -> Result<Option<HashMap<String, AttributeValue>>> {
    let got = db
        .get_item()
        .table_name(table())
        .key("PK", pk(tenant))
        .key("SK", s(format!("DOC#{id}")))
        .send()
        .await?;
    Ok(got.item().cloned())
}

/// Newest documents first (ids are UUID v7, so key order is time order). One page; `after` is the
/// last id of the previous page.
pub async fn list_documents(
    db: &Client,
    tenant: &str,
    limit: i32,
    after: Option<&str>,
) -> Result<Vec<HashMap<String, AttributeValue>>> {
    let mut q = db
        .query()
        .table_name(table())
        .key_condition_expression("PK = :pk AND begins_with(SK, :doc)")
        .expression_attribute_values(":pk", pk(tenant))
        .expression_attribute_values(":doc", s("DOC#"))
        .scan_index_forward(false)
        .limit(limit);
    if let Some(a) = after {
        q = q
            .exclusive_start_key("PK", pk(tenant))
            .exclusive_start_key("SK", s(format!("DOC#{a}")));
    }
    Ok(q.send().await?.items().to_vec())
}

/// Moves a document to `to` only from one of `from`; returns false when it was elsewhere already.
pub async fn transition(
    db: &Client,
    tenant: &str,
    id: &str,
    from: &[Status],
    to: Status,
    extra: Vec<(&str, AttributeValue)>,
) -> Result<bool> {
    let mut expr = String::from("SET #st = :to, updated_at = :now");
    let mut req = db
        .update_item()
        .table_name(table())
        .key("PK", pk(tenant))
        .key("SK", s(format!("DOC#{id}")))
        .expression_attribute_names("#st", "status")
        .expression_attribute_values(":to", s(to.as_str()))
        .expression_attribute_values(":now", s(Utc::now().to_rfc3339()));
    for (i, (name, value)) in extra.into_iter().enumerate() {
        expr.push_str(&format!(", #x{i} = :x{i}"));
        req = req
            .expression_attribute_names(format!("#x{i}"), name)
            .expression_attribute_values(format!(":x{i}"), value);
    }
    let froms: Vec<String> = (0..from.len()).map(|i| format!(":f{i}")).collect();
    for (i, f) in from.iter().enumerate() {
        req = req.expression_attribute_values(format!(":f{i}"), s(f.as_str()));
    }
    let res = req
        .update_expression(expr)
        .condition_expression(format!("#st IN ({})", froms.join(", ")))
        .send()
        .await;
    match res {
        Ok(_) => Ok(true),
        Err(e)
            if e.as_service_error()
                .is_some_and(|x| x.is_conditional_check_failed_exception()) =>
        {
            Ok(false)
        }
        Err(e) => Err(e.into()),
    }
}

pub fn fields_attr(f: &InvoiceFields) -> AttributeValue {
    s(serde_json::to_string(f).expect("fields serialize"))
}

pub async fn webhook(db: &Client, tenant: &str) -> Result<Option<(String, String)>> {
    let got = db
        .get_item()
        .table_name(table())
        .key("PK", pk(tenant))
        .key("SK", s("HOOK"))
        .send()
        .await?;
    Ok(got.item().and_then(|i| {
        Some((
            i.get("url")?.as_s().ok()?.clone(),
            i.get("secret")?.as_s().ok()?.clone(),
        ))
    }))
}

pub async fn put_webhook(db: &Client, tenant: &str, url: &str, secret: &str) -> Result<()> {
    db.put_item()
        .table_name(table())
        .item("PK", pk(tenant))
        .item("SK", s("HOOK"))
        .item("url", s(url))
        .item("secret", s(secret))
        .send()
        .await?;
    Ok(())
}
