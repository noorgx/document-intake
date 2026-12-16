"""CI only: a deterministic OpenAI-compatible stand-in for the model. It reads the invoice number,
vendor, dates and amounts from the text with regexes and answers with a record_invoice tool call,
so the pipeline (Floci, Lambdas, workflow, webhooks) is tested without a GPU. Answer quality is
measured with the real model (scripts/e2e.py on the local qwen3.5, or Claude on Bedrock)."""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def fields(text: str) -> dict:
    def find(pattern):
        m = re.search(pattern, text, re.I)
        return m.group(1).strip() if m else None

    def num(pattern):
        v = find(pattern)
        return float(v.replace(",", "")) if v else None

    cur = "EUR" if "€" in text or "EUR" in text else "GBP" if "£" in text or "GBP" in text else "USD"
    return {
        "invoice_number": find(r"\b((?:INV|BL|NB)-\d{4}-\d+)"),
        "vendor_name": find(r"^\s*([A-Z][\w&., ]+?(?:Ltd|GmbH|Inc|BV|Co|SARL))"),
        "issue_date": find(r"(\d{4}-\d{2}-\d{2})"),
        "currency": cur,
        "total": num(r"(?:Total due|Gross total|TOTAL \w{3})\D*([\d,]+\.\d{2})"),
        "subtotal": num(r"(?:Subtotal|Net|SUBTOTAL)\D*([\d,]+\.\d{2})"),
        "tax": num(r"(?:\bTax\b|VAT|TAX)\D*([\d,]+\.\d{2})"),
        "line_items": [],
    }


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
        text = " ".join(m.get("content") or "" for m in body.get("messages", []) if isinstance(m.get("content"), str))
        reply = {
            "id": "fake", "object": "chat.completion", "model": body.get("model", "fake"),
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "record_invoice", "arguments": json.dumps(fields(text))}}]}}],
            "usage": {"prompt_tokens": len(text) // 4, "completion_tokens": 80, "total_tokens": len(text) // 4 + 80},
        }
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("0.0.0.0", 8098), H).serve_forever()
