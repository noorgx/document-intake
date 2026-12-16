"""Load test of the API path (JWT authorizer, api Lambda, DynamoDB, presign): POST /documents with a
fresh Idempotency-Key, then GET it, for a fixed time at a given concurrency. No model call is made.
Usage: uv run --no-project --with boto3 python scripts/load_api.py [seconds] [concurrency]
Writes artifacts/load_api.json."""

import concurrent.futures as cf
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
ENV = {k: v.strip("'") for k, v in (line.split("=", 1) for line in (ROOT / "dist/local.env").read_text().splitlines() if "=" in line)}
SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 60
CONC = int(sys.argv[2]) if len(sys.argv) > 2 else 16
USER, PASSWORD = "alice@northwind.test", "Local-demo-only-1"

idp = boto3.client("cognito-idp", endpoint_url="http://127.0.0.1:4566", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
TOKEN = idp.initiate_auth(ClientId=ENV["CLIENT_ID"], AuthFlow="USER_PASSWORD_AUTH", AuthParameters={"USERNAME": USER, "PASSWORD": PASSWORD})["AuthenticationResult"]["IdToken"]
HEADERS = {"authorization": f"Bearer {TOKEN}", "content-type": "application/json"}

lock = threading.Lock()
lat = {"POST": [], "GET": []}
codes: dict[str, int] = {}


def timed(method: str, path: str, body: bytes | None = None, extra: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(ENV["API_URL"] + path, method=method, data=body, headers={**HEADERS, **(extra or {})})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, out = r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        code, out = e.code, {}
    except OSError:
        code, out = 0, {}
    ms = (time.perf_counter() - t) * 1000
    with lock:
        lat[method].append(ms)
        codes[f"{method} {code}"] = codes.get(f"{method} {code}", 0) + 1
    return code, out


def worker(deadline: float) -> None:
    while time.time() < deadline:
        code, doc = timed("POST", "/documents", json.dumps({"filename": "load.pdf"}).encode(), {"idempotency-key": str(uuid.uuid4())})
        if code == 201:
            timed("GET", f"/documents/{doc['id']}")


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(len(xs) * p))], 1) if xs else 0.0


t0 = time.time()
with cf.ThreadPoolExecutor(CONC) as pool:
    for _ in range(CONC):
        pool.submit(worker, t0 + SECONDS)
wall = time.time() - t0
total = sum(len(v) for v in lat.values())
errors = sum(n for k, n in codes.items() if not (k.endswith(" 201") or k.endswith(" 200")))
summary = {
    "seconds": round(wall, 1),
    "concurrency": CONC,
    "requests": total,
    "requests_per_second": round(total / wall, 1),
    "error_rate": round(errors / total, 4) if total else None,
    "codes": codes,
    **{f"{m.lower()}_ms": {"p50": pct(v, 0.5), "p95": pct(v, 0.95), "p99": pct(v, 0.99), "mean": round(statistics.mean(v), 1) if v else 0} for m, v in lat.items()},
}
(ROOT / "artifacts").mkdir(exist_ok=True)
(ROOT / "artifacts/load_api.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary, indent=1))
