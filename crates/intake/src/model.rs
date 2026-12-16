use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    AwaitingUpload,
    Processing,
    Extracted,
    NeedsReview,
    Failed,
}

impl Status {
    pub fn as_str(self) -> &'static str {
        match self {
            Status::AwaitingUpload => "awaiting_upload",
            Status::Processing => "processing",
            Status::Extracted => "extracted",
            Status::NeedsReview => "needs_review",
            Status::Failed => "failed",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct LineItem {
    pub description: String,
    pub quantity: f64,
    pub unit_price: f64,
    pub amount: f64,
}

/// What the model extracts from an invoice. Every field is optional: a missing field is a review
/// reason, not a crash.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct InvoiceFields {
    pub invoice_number: Option<String>,
    pub vendor_name: Option<String>,
    pub vendor_tax_id: Option<String>,
    pub buyer_name: Option<String>,
    pub issue_date: Option<String>,
    pub due_date: Option<String>,
    pub currency: Option<String>,
    pub subtotal: Option<f64>,
    pub tax: Option<f64>,
    pub total: Option<f64>,
    #[serde(default)]
    pub line_items: Vec<LineItem>,
}

/// The payload that moves through the Step Functions workflow.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Job {
    pub tenant: String,
    pub document_id: String,
    pub bucket: String,
    pub key: String,
    #[serde(default)]
    pub text: Option<String>,
    #[serde(default)]
    pub fields: Option<InvoiceFields>,
    #[serde(default)]
    pub problems: Vec<String>,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default)]
    pub input_tokens: u64,
    #[serde(default)]
    pub output_tokens: u64,
}
