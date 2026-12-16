//! Checks that do not trust the model: line items add up to the subtotal, subtotal plus tax equals
//! the total, dates parse and the due date is not before the issue date, required fields exist.
use chrono::NaiveDate;

use crate::model::InvoiceFields;

const CENTS: f64 = 0.015; // rounding slack: amounts are in currency units with 2 decimals

pub fn problems(f: &InvoiceFields) -> Vec<String> {
    let mut p = Vec::new();
    for (name, missing) in [
        (
            "invoice_number",
            f.invoice_number.as_deref().is_none_or(str::is_empty),
        ),
        (
            "vendor_name",
            f.vendor_name.as_deref().is_none_or(str::is_empty),
        ),
        ("issue_date", f.issue_date.is_none()),
        ("currency", f.currency.is_none()),
        ("total", f.total.is_none()),
    ] {
        if missing {
            p.push(format!("{name} missing"));
        }
    }
    if !f.line_items.is_empty()
        && let Some(sub) = f.subtotal
    {
        let sum: f64 = f.line_items.iter().map(|l| l.amount).sum();
        if (sum - sub).abs() > CENTS {
            p.push(format!(
                "line items add up to {sum:.2}, subtotal says {sub:.2}"
            ));
        }
        for l in &f.line_items {
            if (l.quantity * l.unit_price - l.amount).abs() > CENTS {
                p.push(format!(
                    "line '{}': {} x {:.2} is not {:.2}",
                    l.description, l.quantity, l.unit_price, l.amount
                ));
            }
        }
    }
    if let (Some(sub), Some(tax), Some(total)) = (f.subtotal, f.tax, f.total)
        && (sub + tax - total).abs() > CENTS
    {
        p.push(format!(
            "subtotal {sub:.2} + tax {tax:.2} is not total {total:.2}"
        ));
    }
    let date = |s: &Option<String>| {
        s.as_deref()
            .map(|d| NaiveDate::parse_from_str(d, "%Y-%m-%d"))
    };
    match (date(&f.issue_date), date(&f.due_date)) {
        (Some(Err(_)), _) => p.push("issue_date is not YYYY-MM-DD".into()),
        (_, Some(Err(_))) => p.push("due_date is not YYYY-MM-DD".into()),
        (Some(Ok(i)), Some(Ok(d))) if d < i => p.push("due_date is before issue_date".into()),
        _ => {}
    }
    if let Some(c) = &f.currency
        && !(c.len() == 3 && c.chars().all(|ch| ch.is_ascii_uppercase()))
    {
        p.push(format!("currency '{c}' is not an ISO code"));
    }
    p
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::LineItem;

    fn good() -> InvoiceFields {
        InvoiceFields {
            invoice_number: Some("INV-2026-1000".into()),
            vendor_name: Some("Kelpworks GmbH".into()),
            issue_date: Some("2026-10-01".into()),
            due_date: Some("2026-10-31".into()),
            currency: Some("EUR".into()),
            subtotal: Some(49.0),
            tax: Some(9.31),
            total: Some(58.31),
            line_items: vec![LineItem {
                description: "Paper".into(),
                quantity: 2.0,
                unit_price: 24.5,
                amount: 49.0,
            }],
            ..Default::default()
        }
    }

    #[test]
    fn a_consistent_invoice_has_no_problems() {
        assert!(problems(&good()).is_empty());
    }

    #[test]
    fn catches_bad_arithmetic_dates_and_missing_fields() {
        let mut f = good();
        f.total = Some(60.0);
        f.line_items[0].amount = 48.0;
        f.due_date = Some("2026-09-01".into());
        f.invoice_number = None;
        f.currency = Some("euro".into());
        let p = problems(&f);
        assert!(p.iter().any(|x| x.starts_with("invoice_number missing")));
        assert!(p.iter().any(|x| x.contains("is not total 60.00")));
        assert!(
            p.iter()
                .any(|x| x.starts_with("line items add up to 48.00"))
        );
        assert!(p.iter().any(|x| x.contains("2 x 24.50 is not 48.00")));
        assert!(p.iter().any(|x| x == "due_date is before issue_date"));
        assert!(p.iter().any(|x| x.contains("not an ISO code")));
    }
}
