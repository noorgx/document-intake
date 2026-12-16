"""Local only: an OpenAI-compatible pass-through between Floci's Bedrock proxy and Ollama that adds
reasoning_effort "none", so the local qwen3.5 answers directly instead of thinking until it runs out
of tokens. Production calls Bedrock (Claude) and never touches this."""

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ.get("UPSTREAM", "http://ollama:11434")


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        body.setdefault("reasoning_effort", "none")
        req = urllib.request.Request(UPSTREAM + self.path, data=json.dumps(body).encode(), headers={"content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                data, status = r.read(), r.status
        except urllib.error.HTTPError as e:
            data, status = e.read(), e.code
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        with urllib.request.urlopen(UPSTREAM + self.path, timeout=30) as r:
            data = r.read()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("0.0.0.0", 8098), H).serve_forever()
