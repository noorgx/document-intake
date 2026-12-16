"""End to end against the deployed stack (local emulator or AWS): sign in with Cognito, register a
webhook, upload N invoices through presigned URLs, wait for each to finish, then score the extracted
fields against the ground truth and check the webhook deliveries.
Usage: uv run --with boto3 python scripts/e2e.py [N] [--concurrency 8]
Writes artifacts/e2e.json."""

import concurrent.futures as cf
import json
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
ENV = dict(line.split("=", 1) for line in (ROOT / "dist/local.env").read_text().splitlines() if "=" in line)
ENV = {k: v.strip("'") for k, v in ENV.items()}
ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://127.0.0.1:4566")
SINK = os.environ.get("WEBHOOK_SINK", "http://127.0.0.1:8099")
N = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 12
CONC = int(sys.argv[sys.argv.index("--concurrency") + 1]) if "--concurrency" in sys.argv else 8
TRUTH = json.loads((ROOT / "corpus/invoices/truth.json").read_text())
FIELDS = ["invoice_number", "vendor_name", "vendor_tax_id", "buyer_name", "issue_date", "due_date", "currency", "subtotal", "tax", "total"]
USER, PASSWORD = "alice@northwind.test", "Local-demo-only-1"

idp = boto3.client("cognito-idp", endpoint_url=ENDPOINT, region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
try:
    idp.admin_create_user(UserPoolId=ENV["POOL_ID"], Username=USER, UserAttributes=[{"Name": "custom:tenant", "Value": "northwind"}], MessageAction="SUPPRESS")
except idp.exceptions.UsernameExistsException:
    pass
idp.admin_set_user_password(UserPoolId=ENV["POOL_ID"], Username=USER, Password=PASSWORD, Permanent=True)
TOKEN = idp.initiate_auth(ClientId=ENV["CLIENT_ID"], AuthFlow="USER_PASSWORD_AUTH", AuthParameters={"USERNAME": USER, "PASSWORD": PASSWORD})["AuthenticationResult"]["IdToken"]


def call(method: str, path: str, body: dict | None = None, headers: dict | None = None, tries: int = 4) -> tuple[int, dict]:
    # The emulator drops a connection now and then under load; the API is idempotent, so retry.
    for i in range(tries):
        try:
            return _call(method, path, body, headers)
        except (ConnectionError, urllib.error.URLError):
            if i == tries - 1:
                raise
            time.sleep(1 + i)
    raise AssertionError("unreachable")


def _call(method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(ENV["API_URL"] + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"authorization": f"Bearer {TOKEN}", "content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def run_one(name: str) -> dict:
    started = time.time()
    status, doc = call("POST", "/documents", {"filename": name}, {"idempotency-key": f"{name}-{RUN}"})
    assert status == 201, (status, doc)
    put = urllib.request.Request(doc["upload_url"], data=(ROOT / "corpus/invoices" / name).read_bytes(), method="PUT", headers={"content-type": "application/pdf"})
    urllib.request.urlopen(put, timeout=30).read()
    while time.time() - started < 300:
        _, d = call("GET", f"/documents/{doc['id']}")
        if d.get("status") in ("extracted", "needs_review", "failed"):
            return {"file": name, "id": doc["id"], "seconds": round(time.time() - started, 1), **d}
        time.sleep(2)
    return {"file": name, "id": doc["id"], "status": "timeout", "seconds": round(time.time() - started, 1)}


def score(r: dict) -> dict:
    t, f = TRUTH[r["file"]], r.get("fields") or {}
    ok = {}
    for k in FIELDS:
        want, got = t.get(k), f.get(k)
        ok[k] = (abs(float(got) - float(want)) < 0.01) if isinstance(want, float) and isinstance(got, (int, float)) else (str(got).strip().lower() == str(want).strip().lower())
    items_ok = len(f.get("line_items") or []) == len(t["line_items"])
    return {"fields_correct": sum(ok.values()), "fields_total": len(FIELDS), "line_items_count_ok": items_ok, "wrong": [k for k, v in ok.items() if not v]}


RUN = str(int(time.time()))
assert call("PUT", "/webhook", {"url": "http://host.docker.internal:8099/hook", "secret": "local-webhook-secret-123"})[0] == 200
# Same idempotency key twice: one document, the second call answers 200 with the same id.
a = call("POST", "/documents", {"filename": "classic-00.pdf"}, {"idempotency-key": f"dup-{RUN}"})
b = call("POST", "/documents", {"filename": "classic-00.pdf"}, {"idempotency-key": f"dup-{RUN}"})
idempotent = a[0] == 201 and b[0] == 200 and a[1]["id"] == b[1]["id"]
unauth = urllib.request.Request(ENV["API_URL"] + "/documents", method="POST", data=b"{}", headers={"content-type": "application/json"})
try:
    urllib.request.urlopen(unauth, timeout=30)
    no_token = 200
except urllib.error.HTTPError as e:
    no_token = e.code

files = sorted(TRUTH)[:N]
t0 = time.time()
with cf.ThreadPoolExecutor(CONC) as pool:
    results = list(pool.map(run_one, files))
wall = time.time() - t0
for r in results:
    r.update(score(r) if r.get("fields") else {"fields_correct": 0, "fields_total": len(FIELDS), "line_items_count_ok": False, "wrong": FIELDS})
time.sleep(5)
deliveries = json.loads(urllib.request.urlopen(SINK + "/deliveries", timeout=10).read())
ids = {r["id"] for r in results}
mine = [d for d in deliveries if d["body"].get("data", {}).get("document_id") in ids]
lat = sorted(r["seconds"] for r in results)
summary = {
    "documents": len(results),
    "by_status": {s: sum(r["status"] == s for r in results) for s in ("extracted", "needs_review", "failed", "timeout")},
    "field_accuracy": round(sum(r["fields_correct"] for r in results) / sum(r["fields_total"] for r in results), 3),
    "documents_all_fields_correct": sum(r["fields_correct"] == r["fields_total"] for r in results),
    "line_item_count_correct": sum(r["line_items_count_ok"] for r in results),
    "seconds_p50": statistics.median(lat),
    "seconds_p95": lat[int(len(lat) * 0.95) - 1] if len(lat) > 1 else lat[0],
    "wall_seconds": round(wall, 1),
    "webhooks_delivered": len({d["body"]["data"]["document_id"] for d in mine}),
    "webhook_signatures_valid": all(d["signature_valid"] for d in mine),
    "idempotency_key_reused_same_document": idempotent,
    "no_token_status": no_token,
    "tokens_in_out": [sum(int(r.get("input_tokens") or 0) for r in results), sum(int(r.get("output_tokens") or 0) for r in results)],
}
(ROOT / "artifacts").mkdir(exist_ok=True)
(ROOT / "artifacts/e2e.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, ensure_ascii=True))
print(json.dumps(summary, indent=1))
