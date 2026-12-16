//! Outgoing webhooks are signed like Stripe's: header `X-Intake-Signature: t=<unix>,v1=<hex hmac>`
//! over `<t>.<body>`, so receivers can check origin and reject replays older than a few minutes.
use hmac::{Hmac, Mac};
use sha2::Sha256;

pub fn sign(secret: &str, timestamp: i64, body: &str) -> String {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret.as_bytes()).expect("any key length works");
    mac.update(format!("{timestamp}.{body}").as_bytes());
    format!(
        "t={timestamp},v1={}",
        hex::encode(mac.finalize().into_bytes())
    )
}

pub fn verify(secret: &str, header: &str, body: &str, now: i64, tolerance_s: i64) -> bool {
    let mut t = None;
    let mut v1 = None;
    for part in header.split(',') {
        match part.split_once('=') {
            Some(("t", x)) => t = x.parse::<i64>().ok(),
            Some(("v1", x)) => v1 = Some(x.to_string()),
            _ => {}
        }
    }
    let (Some(t), Some(v1)) = (t, v1) else {
        return false;
    };
    if (now - t).abs() > tolerance_s {
        return false;
    }
    let mut mac = Hmac::<Sha256>::new_from_slice(secret.as_bytes()).expect("any key length works");
    mac.update(format!("{t}.{body}").as_bytes());
    hex::decode(v1).is_ok_and(|sig| mac.verify_slice(&sig).is_ok())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signs_and_verifies_and_rejects_tampering_and_replays() {
        let h = sign("s3cret", 1_000, r#"{"id":"d1"}"#);
        assert!(verify("s3cret", &h, r#"{"id":"d1"}"#, 1_100, 300));
        assert!(!verify("s3cret", &h, r#"{"id":"d2"}"#, 1_100, 300));
        assert!(!verify("other", &h, r#"{"id":"d1"}"#, 1_100, 300));
        assert!(!verify("s3cret", &h, r#"{"id":"d1"}"#, 2_000, 300));
    }
}
