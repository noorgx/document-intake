//! Field extraction through the Bedrock Converse API with one tool whose input schema is the
//! invoice. Tool choice stays "auto" (the current Claude models reject a forced tool choice), and
//! the reply is checked for a tool call. Locally, Floci forwards the same Converse call to a local
//! model; nothing in this file knows the difference.
use anyhow::{Context, Result, bail};
use aws_sdk_bedrockruntime::{
    Client,
    types::{
        AutoToolChoice, ContentBlock, ConversationRole, ConverseOutput, InferenceConfiguration,
        Message, SystemContentBlock, Tool, ToolChoice, ToolConfiguration, ToolInputSchema,
        ToolSpecification,
    },
};
use aws_smithy_types::{Document, Number};
use serde_json::{Value, json};

use crate::model::InvoiceFields;

pub const TOOL: &str = "record_invoice";

const SYSTEM: &str = "You read the text of one invoice and record its fields by calling the record_invoice tool exactly once. \
Copy values as printed, but write dates as YYYY-MM-DD, amounts as plain numbers (no currency symbol, no thousands separator) \
and the currency as an ISO 4217 code (EUR, GBP, USD). The subtotal is before tax, the total is what is due. \
Look for the seller's tax number near the seller's name or in the footer. Leave a field out if the invoice does not show it; never guess.";

pub fn schema() -> Value {
    let s = json!({"type": "string"});
    let n = json!({"type": "number"});
    json!({
        "type": "object",
        "properties": {
            "invoice_number": s, "vendor_name": s, "buyer_name": s,
            "vendor_tax_id": {"type": "string", "description": "The seller's VAT, EIN or tax registration number as printed, prefix included (for example US-EIN 12-3456789)"},
            "issue_date": {"type": "string", "description": "YYYY-MM-DD"},
            "due_date": {"type": "string", "description": "YYYY-MM-DD"},
            "currency": {"type": "string", "description": "ISO 4217 code"},
            "subtotal": n, "total": n,
            "tax": {"type": "number", "description": "Tax amount (VAT, sales tax). 0 when the invoice shows 0.00 or says exempt"},
            "line_items": {"type": "array", "items": {"type": "object", "properties": {
                "description": s, "quantity": n, "unit_price": n, "amount": n
            }, "required": ["description", "quantity", "unit_price", "amount"]}}
        },
        "required": ["invoice_number", "vendor_name", "issue_date", "currency", "subtotal", "tax", "total"]
    })
}

pub fn to_doc(v: &Value) -> Document {
    match v {
        Value::Null => Document::Null,
        Value::Bool(b) => Document::Bool(*b),
        Value::Number(n) => match (n.as_u64(), n.as_i64()) {
            (Some(u), _) => Document::Number(Number::PosInt(u)),
            (_, Some(i)) => Document::Number(Number::NegInt(i)),
            _ => Document::Number(Number::Float(n.as_f64().unwrap_or(0.0))),
        },
        Value::String(s) => Document::String(s.clone()),
        Value::Array(a) => Document::Array(a.iter().map(to_doc).collect()),
        Value::Object(o) => {
            Document::Object(o.iter().map(|(k, v)| (k.clone(), to_doc(v))).collect())
        }
    }
}

pub fn from_doc(d: &Document) -> Value {
    match d {
        Document::Null => Value::Null,
        Document::Bool(b) => json!(b),
        Document::Number(Number::PosInt(u)) => json!(u),
        Document::Number(Number::NegInt(i)) => json!(i),
        Document::Number(Number::Float(f)) => json!(f),
        Document::String(s) => json!(s),
        Document::Array(a) => Value::Array(a.iter().map(from_doc).collect()),
        Document::Object(o) => {
            Value::Object(o.iter().map(|(k, v)| (k.clone(), from_doc(v))).collect())
        }
    }
}

/// Some models send numbers as strings ("1,234.50"); accept those and normalize.
pub fn normalize(mut v: Value) -> Value {
    fn fix(x: &mut Value) {
        if let Value::String(s) = x {
            let cleaned: String = s
                .chars()
                .filter(|c| c.is_ascii_digit() || *c == '.' || *c == '-')
                .collect();
            if let Ok(n) = cleaned.parse::<f64>() {
                *x = json!(n);
            }
        }
    }
    for k in ["subtotal", "tax", "total"] {
        if let Some(x) = v.get_mut(k) {
            fix(x);
        }
    }
    if let Some(items) = v.get_mut("line_items").and_then(Value::as_array_mut) {
        for it in items {
            for k in ["quantity", "unit_price", "amount"] {
                if let Some(x) = it.get_mut(k) {
                    fix(x);
                }
            }
        }
    }
    v
}

pub struct Extraction {
    pub fields: InvoiceFields,
    pub input_tokens: u64,
    pub output_tokens: u64,
}

pub async fn extract(client: &Client, model_id: &str, text: &str) -> Result<Extraction> {
    let tool = ToolSpecification::builder()
        .name(TOOL)
        .description("Record the fields of the invoice.")
        .input_schema(ToolInputSchema::Json(to_doc(&schema())))
        .build()?;
    let resp = client
        .converse()
        .model_id(model_id)
        .system(SystemContentBlock::Text(SYSTEM.into()))
        .messages(
            Message::builder()
                .role(ConversationRole::User)
                .content(ContentBlock::Text(format!("Invoice text:\n\n{text}")))
                .build()?,
        )
        .tool_config(
            ToolConfiguration::builder()
                .tools(Tool::ToolSpec(tool))
                .tool_choice(ToolChoice::Auto(AutoToolChoice::builder().build()))
                .build()?,
        )
        .inference_config(InferenceConfiguration::builder().max_tokens(2048).build())
        .send()
        .await
        .context("Bedrock Converse failed")?;
    let usage = resp.usage();
    let (input_tokens, output_tokens) = usage
        .map(|u| (u.input_tokens() as u64, u.output_tokens() as u64))
        .unwrap_or((0, 0));
    let Some(ConverseOutput::Message(msg)) = resp.output() else {
        bail!("no message in the reply")
    };
    for block in msg.content() {
        if let ContentBlock::ToolUse(t) = block
            && t.name() == TOOL
        {
            let fields: InvoiceFields = serde_json::from_value(normalize(from_doc(t.input())))
                .context("tool input does not match the invoice schema")?;
            return Ok(Extraction {
                fields,
                input_tokens,
                output_tokens,
            });
        }
    }
    bail!(
        "the model answered without calling {TOOL} (stop reason {:?})",
        resp.stop_reason()
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn document_round_trip_keeps_the_schema() {
        assert_eq!(from_doc(&to_doc(&schema())), schema());
    }

    #[test]
    fn numbers_sent_as_strings_are_normalized() {
        let v = normalize(
            json!({"total": "1,234.50", "line_items": [{"amount": "€12.00", "quantity": "2"}]}),
        );
        assert_eq!(v["total"], json!(1234.5));
        assert_eq!(v["line_items"][0]["amount"], json!(12.0));
        assert_eq!(v["line_items"][0]["quantity"], json!(2.0));
    }
}
