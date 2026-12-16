"""Writes docs/diagrams/architecture.drawio (9 pages). Run: python scripts/generate_diagrams.py
Export: draw.io -x -f png -p <page, from 1> -o docs/diagrams/<n>.png docs/diagrams/architecture.drawio
"""

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "diagrams" / "architecture.drawio"

# One color meaning on every page
OURS = "#1971C2"  # built in this repo
EXT = "#E8590C"  # outside systems and people's tools
DATA = "#2B8A3E"  # data stores, queues, caches
INFRA = "#495057"  # hosting, CI, network
RED = "#C92A2A"  # failure path
GREY = "#868E96"
FILL = {OURS: "#E7F5FF", EXT: "#FFF4E6", DATA: "#EBFBEE", INFRA: "#F1F3F5", RED: "#FFF5F5"}

# AWS architecture icon colors (official categories)
AWS_COMPUTE = "#ED7100"
AWS_DB = "#C925D1"
AWS_STORAGE = "#7AA116"
AWS_NET = "#8C4FFF"
AWS_SEC = "#DD344C"
AWS_MGMT = "#E7157B"
AWS_APP = "#E7157B"


class Page:
    def __init__(self, key, name, w=1500, h=900):
        self.key, self.name, self.w, self.h = key, name, w, h
        self.cells, self.n = [], 1

    def id(self):
        self.n += 1
        return f"{self.key}{self.n}"

    def add(self, style, value="", x=0, y=0, w=120, h=60, parent="1", edge=False, src=None, tgt=None, points=None):
        cid = self.id()
        a = f'id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" parent="{parent}"'
        if edge:
            a += ' edge="1"' + (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
            pts = ""
            if points:
                pts = '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
            geo = f'<mxGeometry relative="1" as="geometry">{pts}</mxGeometry>'
        else:
            a += ' vertex="1"'
            geo = f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        self.cells.append(f"<mxCell {a}>{geo}</mxCell>")
        return cid

    def title(self, text, sub=""):
        self.add("text;html=1;fontSize=20;fontStyle=1;align=left;verticalAlign=middle;", text, 40, 16, 1000, 32)
        if sub:
            self.add("text;html=1;fontSize=12;fontColor=#495057;align=left;verticalAlign=middle;", sub, 40, 46, 1300, 22)

    def box(self, label, x, y, w, h, color, bold=False, size=12):
        return self.add(
            f"rounded=1;arcSize=8;html=1;whiteSpace=wrap;fillColor={FILL.get(color, '#FFFFFF')};strokeColor={color};"
            f"strokeWidth=1.5;fontSize={size};{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def db(self, label, x, y, w=120, h=74, color=DATA):
        return self.add(
            f"shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=10;html=1;whiteSpace=wrap;fillColor={FILL[color]};"
            f"strokeColor={color};strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def queue(self, label, x, y, w=150, h=48):
        return self.add(
            f"shape=mxgraph.basic.layered_rect;dx=8;html=1;whiteSpace=wrap;fillColor={FILL[DATA]};strokeColor={DATA};"
            "strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def redis(self, label, x, y, size=54):
        # Official Redis logo shape from the draw.io "mscae" / "cisco" set is not stable; use the AWS ElastiCache icon.
        return self.aws("elasticache_for_redis", label, x, y, AWS_DB, size)

    def group(self, label, x, y, w, h, color, dashed=True):
        return self.add(
            f"rounded=1;arcSize=3;html=1;fillColor=none;{'dashed=1;' if dashed else ''}strokeColor={color};strokeWidth=2;"
            f"verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontStyle=1;fontColor={color};fontSize=12;",
            label,
            x,
            y,
            w,
            h,
        )

    def aws_group(self, kind, label, x, y, w, h, stroke, dashed=False):
        icons = {
            "cloud": "group_aws_cloud_alt",
            "region": "group_region",
            "vpc": "group_vpc2",
            "public": "group_security_group",
            "private": "group_security_group",
            "az": None,
        }
        icon = icons.get(kind)
        style = (
            f"points=[];outlineConnect=0;html=1;whiteSpace=wrap;fontSize=12;fontStyle=1;container=1;collapsible=0;"
            f"recursiveResize=0;shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.{icon};strokeColor={stroke};fillColor=none;"
            f"verticalAlign=top;align=left;spacingLeft=30;fontColor={stroke};{'dashed=1;' if dashed else 'dashed=0;'}"
            if icon
            else f"rounded=0;html=1;fillColor=none;dashed=1;strokeColor={stroke};verticalAlign=top;align=center;fontColor={stroke};fontSize=12;fontStyle=1;"
        )
        return self.add(style, label, x, y, w, h)

    def aws(self, res, label, x, y, color, size=54):
        return self.add(
            f"sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;fillColor={color};strokeColor=#ffffff;dashed=0;"
            f"verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;"
            f"shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{res};labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def person(self, label, x, y):
        return self.add(
            "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;outlineConnect=0;fontSize=12;"
            "strokeColor=#343A40;fillColor=#FFFFFF;",
            label,
            x,
            y,
            30,
            56,
        )

    def arrow(self, s, t, label="", color=GREY, dashed=False, points=None, both=False):
        return self.add(
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};strokeWidth=1.5;"
            f"fontSize=10;labelBackgroundColor=#FFFFFF;{'dashed=1;' if dashed else ''}{'startArrow=block;startFill=1;' if both else ''}",
            label,
            edge=True,
            src=s,
            tgt=t,
            points=points,
        )

    def line(self, s, t, label=""):
        return self.add(
            f"endArrow=none;html=1;strokeColor={GREY};fontSize=10;labelBackgroundColor=#FFFFFF;", label, edge=True, src=s, tgt=t
        )

    def text(self, label, x, y, w=300, h=24, size=11, bold=False, color="#212529", align="left"):
        return self.add(
            f"text;html=1;whiteSpace=wrap;align={align};verticalAlign=middle;fontSize={size};fontColor={color};"
            f"{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def legend(self, x, y):
        self.text("Legend", x, y, 120, 20, 12, True)
        for i, (c, t) in enumerate(
            [
                (OURS, "Built in this repo"),
                (EXT, "Outside system / user tool"),
                (DATA, "Data store / queue / cache"),
                (INFRA, "Hosting / CI / network"),
                (RED, "Failure path"),
            ]
        ):
            self.add(f"rounded=1;html=1;fillColor={FILL[c]};strokeColor={c};strokeWidth=1.5;", "", x, y + 26 + i * 22, 16, 14)
            self.text(t, x + 24, y + 21 + i * 22, 190, 22, 11)

    def table(self, title, fields, x, y, color=DATA, w=240):
        h = 26 + 16 * len(fields)
        cid = self.add(
            f"swimlane;fontStyle=1;startSize=26;fillColor={FILL.get(color, '#fff')};strokeColor={color};html=1;fontSize=12;",
            title,
            x,
            y,
            w,
            h,
        )
        self.add(
            "text;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;whiteSpace=wrap;",
            "<br>".join(fields),
            0,
            26,
            w,
            h - 26,
            parent=cid,
        )
        return cid

    def az(self, path, label, x, y, size=50):
        return self.add(
            f"image;aspect=fixed;html=1;points=[];align=center;fontSize=11;image=img/lib/azure2/{path}.svg;"
            "verticalLabelPosition=bottom;verticalAlign=top;labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            size,
            size,
        )

    def phone(self, label, x, y, color=OURS):
        return self.add(
            f"shape=mxgraph.android.phone2;strokeWidth=2;html=1;fillColor={FILL[color]};strokeColor={color};"
            "verticalLabelPosition=bottom;verticalAlign=top;fontSize=11;whiteSpace=wrap;",
            label,
            x,
            y,
            50,
            90,
        )

    def state(self, label, x, y, color=OURS, w=150, h=50):
        return self.add(
            f"rounded=1;arcSize=30;html=1;whiteSpace=wrap;fillColor={FILL[color]};strokeColor={color};fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def dot(self, x, y):
        return self.add("ellipse;html=1;fillColor=#212529;strokeColor=none;", "", x, y, 20, 20)

    def xml(self):
        edges = [c for c in self.cells if 'edge="1"' in c]
        others = [c for c in self.cells if 'edge="1"' not in c]
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(edges + others)
        return (
            f'<diagram id="{self.key}" name="{escape(self.name)}"><mxGraphModel dx="{self.w}" dy="{self.h}" grid="1" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.w}" '
            f'pageHeight="{self.h}" math="0" shadow="0"><root>{body}</root></mxGraphModel></diagram>'
        )


pages = []


def msg(p, xs, a, b, label, y, color="#212529"):
    p.add(
        f"endArrow=block;endFill=1;html=1;strokeColor={color};fontSize=10;labelBackgroundColor=#FFFFFF;verticalAlign=bottom;fontColor={color};",
        label,
        edge=True,
    )
    p.cells[-1] = p.cells[-1].replace(
        '<mxGeometry relative="1" as="geometry"></mxGeometry>',
        f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y}" as="sourcePoint"/><mxPoint x="{xs[b]}" y="{y}" as="targetPoint"/></mxGeometry>'
        if a != b
        # A call to itself: a short loop to the right of the lifeline.
        else f'<mxGeometry relative="1" as="geometry"><mxPoint x="{xs[a]}" y="{y - 8}" as="sourcePoint"/><mxPoint x="{xs[a]}" y="{y + 8}" as="targetPoint"/>'
        f'<Array as="points"><mxPoint x="{xs[a] + 40}" y="{y - 8}"/><mxPoint x="{xs[a] + 40}" y="{y + 8}"/></Array></mxGeometry>',
    )


def lifelines(p, cols, top=90, gap=270, x0=60, height=780):
    xs = []
    for i, (n, c) in enumerate(cols):
        x = x0 + i * gap
        xs.append(x + 90)
        p.box(f"<b>{n}</b>", x, top, 180, 40, c)
        p.add(f"line;strokeWidth=1;direction=south;html=1;dashed=1;strokeColor={GREY};", "", x + 89, top + 40, 2, height)
    return xs




# ---------- 1. Context ----------
p = Page("ctx", "1 System context", 1450, 700)
p.title("System context (C4 level 1)", "Tenants upload invoices; fields come back as JSON and a signed webhook")
user = p.person("Tenant user (AP clerk)", 60, 170)
sysint = p.person("Tenant system (ERP)", 60, 420)
app = p.box("<b>Document intake</b><br>upload, extract text, extract fields,<br>validate, store, notify", 420, 280, 320, 110, OURS)
idp = p.box("<b>Amazon Cognito</b><br>sign-in, tenant claim in the ID token", 880, 120, 300, 60, EXT)
bed = p.box("<b>Amazon Bedrock</b><br>Claude Haiku 5.5, Converse + tool use", 880, 230, 300, 60, EXT)
erp = p.box("<b>Tenant webhook endpoint</b><br>HMAC-SHA256 signed POST", 880, 340, 300, 60, EXT)
p.arrow(user, app, "POST /documents, PUT to presigned URL")
p.arrow(sysint, app, "GET /documents/{id}")
p.arrow(app, idp, "JWT verify (JWKS)")
p.arrow(app, bed, "one call per invoice")
p.arrow(app, erp, "DocumentProcessed")
p.legend(1220, 520)
pages.append(p)

# ---------- 2. Containers ----------
p = Page("cnt", "2 Containers", 1500, 820)
p.title("Containers (C4 level 2)", "Seven Rust Lambdas; queues and conditional writes make every step safe to retry")
api = p.aws("api_gateway", "HTTP API<br>JWT authorizer", 60, 200, AWS_NET)
fapi = p.aws("lambda_function", "api", 260, 200, AWS_COMPUTE)
s3 = p.aws("s3", "S3 intake-docs<br>tenant/id/file.pdf", 460, 200, AWS_STORAGE)
q = p.aws("sqs", "SQS uploads<br>DLQ after 3", 660, 200, AWS_APP)
st = p.aws("lambda_function", "starter", 860, 200, AWS_COMPUTE)
sfn = p.group("Step Functions: intake (Standard)", 520, 380, 760, 170, AWS_APP)
t1 = p.aws("lambda_function", "extract-text<br>pdf-extract", 570, 430, AWS_COMPUTE)
t2 = p.aws("lambda_function", "extract-fields<br>Converse tool", 760, 430, AWS_COMPUTE)
t3 = p.aws("lambda_function", "validate<br>sums, dates", 950, 430, AWS_COMPUTE)
t4 = p.aws("lambda_function", "store", 1140, 430, AWS_COMPUTE)
ddb = p.aws("dynamodb", "DynamoDB intake<br>single table", 260, 420, AWS_DB)
bedr = p.aws("bedrock", "Bedrock", 760, 640, AWS_MGMT)
eb = p.aws("eventbridge", "EventBridge<br>retry 8, DLQ", 1140, 640, AWS_APP)
nt = p.aws("lambda_function", "notifier<br>HMAC sign", 1340, 640, AWS_COMPUTE)
p.arrow(api, fapi, "")
p.arrow(fapi, ddb, "doc + idempotency key")
p.arrow(fapi, s3, "presign PUT")
p.arrow(s3, q, "ObjectCreated")
p.arrow(q, st, "batch 10")
p.arrow(st, sfn, "StartExecution name=id")
p.arrow(t1, t2, "")
p.arrow(t2, t3, "")
p.arrow(t3, t4, "")
p.arrow(t2, bedr, "")
p.arrow(t4, ddb, "conditional on processing", points=[(1167, 600), (287, 600)])
p.arrow(t4, eb, "")
p.arrow(eb, nt, "")
p.legend(60, 640)
pages.append(p)

# ---------- 3. Deployment ----------
p = Page("dep", "3 Deployment (AWS)", 1500, 820)
p.title("Deployment (AWS, Terraform)", "Serverless: no VPC, no servers. GitHub Actions deploys with OIDC; locally the same CLI calls run on Floci")
cloud = p.aws_group("cloud", "AWS account", 40, 90, 1100, 680, "#232F3E")
reg = p.aws_group("region", "us-east-1", 70, 130, 1040, 610, "#147EBA", dashed=True)
items = [
    ("cognito", "Cognito user pool", AWS_SEC), ("api_gateway", "HTTP API ($default)", AWS_NET), ("lambda", "7 Lambdas arm64<br>provided.al2023", AWS_COMPUTE),
    ("step_functions", "Step Functions", AWS_APP), ("sqs", "SQS + 2 DLQs", AWS_APP), ("eventbridge", "EventBridge rule", AWS_APP),
    ("s3", "S3 (KMS, 90-day expiry)", AWS_STORAGE), ("dynamodb", "DynamoDB on demand, PITR", AWS_DB), ("bedrock", "Bedrock inference profile", AWS_MGMT),
    ("cloudwatch_2", "CloudWatch logs 30 d,<br>DLQ + failure alarms", AWS_MGMT), ("xray", "X-Ray traces", AWS_MGMT), ("identity_and_access_management", "IAM: one role per function", AWS_SEC),
]
for i, (r, lbl, c) in enumerate(items):
    p.aws(r, lbl, 130 + (i % 4) * 240, 200 + (i // 4) * 170, c)
gh = p.box("<b>GitHub Actions</b><br>OIDC role, main branch only", 1180, 200, 260, 70, INFRA)
loc = p.box("<b>Local / CI</b><br>Floci on :4566, Lambdas in Docker,<br>Bedrock proxied to qwen3.5 (Ollama)<br>or a fake model in CI", 1180, 420, 260, 110, INFRA)
p.arrow(gh, cloud, "terraform apply,<br>UpdateFunctionCode")
pages.append(p)

# ---------- 4. Data flow ----------
p = Page("df", "4 Data flow", 1500, 700)
p.title("Data flow", "What leaves each step; PDFs never pass through the API Lambda")
nodes = [
    ("PDF (client)", EXT), ("S3 object<br>tenant/id/file", DATA), ("S3 event<br>bucket + key", DATA), ("text<br>(~2 KB)", OURS),
    ("fields JSON<br>+ token usage", OURS), ("problems[]", OURS), ("DynamoDB item<br>status, fields", DATA), ("event<br>DocumentProcessed", DATA), ("signed POST", EXT),
]
ids = []
for i, (lbl, c) in enumerate(nodes):
    x = 40 + (i % 5) * 285
    y = 140 if i < 5 else 380
    ids.append(p.box(lbl, x, y, 200, 70, c))
for a, b, lbl in [(0, 1, "presigned PUT"), (1, 2, "notification"), (2, 3, "pdf-extract"), (3, 4, "Converse"), (4, 5, "validate"), (5, 6, "conditional put"), (6, 7, "PutEvents"), (7, 8, "notifier")]:
    p.arrow(ids[a], ids[b], lbl)
p.text("Limits: 10 MB per upload URL expiry 15 min; text capped before the model call; fields stored as a map, problems as a list.", 40, 560, 1200, 30, 12)
pages.append(p)

# ---------- 5. Sequence ----------
p = Page("seq", "5 Sequence: upload to webhook", 1600, 900)
p.title("Sequence: one invoice, with the failure paths (red)", "")
cols = [("Client", EXT), ("API + Lambda", OURS), ("S3 / SQS", DATA), ("starter", OURS), ("Step Functions", OURS), ("Bedrock", EXT)]
xs = lifelines(p, cols, gap=250, height=780)
y = 160
for a, b, t, c in [
    (0, 1, "POST /documents (Bearer ID token, Idempotency-Key)", "#212529"),
    (1, 0, "201 id + presigned URL (same key again: 200, same id)", "#212529"),
    (0, 2, "PUT PDF", "#212529"),
    (2, 3, "ObjectCreated via SQS", "#212529"),
    (3, 4, "awaiting_upload to processing (conditional), StartExecution name=id", "#212529"),
    (3, 3, "duplicate message: ExecutionAlreadyExists, skipped", RED),
    (4, 4, "extract text; no text layer: failed (NoText)", RED),
    (4, 5, "Converse with record_invoice tool", "#212529"),
    (5, 4, "throttled: retry 3x with backoff, then failed", RED),
    (5, 4, "tool_use input (fields)", "#212529"),
    (4, 4, "validate: totals off by > 1.5 cents: needs_review", RED),
    (4, 4, "store (conditional on processing), PutEvents", "#212529"),
    (4, 0, "webhook signed with tenant secret", "#212529"),
    (4, 0, "endpoint 5xx: EventBridge retries 8x within 1 h, then DLQ + alarm", RED),
    (0, 1, "GET /documents/{id}: extracted, fields", "#212529"),
]:
    msg(p, xs, a, b, t, y, c)
    y += 44
pages.append(p)

# ---------- 6. Use cases ----------
p = Page("uc", "6 Use cases", 1300, 700)
p.title("Use cases", "")
sysb = p.group("Document intake", 330, 90, 620, 560, OURS, dashed=False)
u1 = p.person("AP clerk", 120, 200)
u2 = p.person("ERP integration", 120, 430)
u3 = p.person("Operator", 1080, 300)
ucs = ["Upload an invoice", "See status and fields", "Fix a needs_review document", "Register a webhook", "Receive signed results", "Replay a DLQ message", "Watch alarms and traces"]
uid = [p.add("ellipse;html=1;whiteSpace=wrap;fillColor=#E7F5FF;strokeColor=#1971C2;fontSize=11;", t, 470, 120 + i * 72, 300, 50) for i, t in enumerate(ucs)]
for a, i in [(u1, 0), (u1, 1), (u1, 2), (u2, 3), (u2, 4), (u2, 1), (u3, 5), (u3, 6)]:
    p.line(a, uid[i])
pages.append(p)

# ---------- 7. Modules ----------
p = Page("mod", "7 Modules", 1500, 760)
p.title("Modules (Rust workspace)", "One library crate; each Lambda is a thin main.rs")
lib = p.group("crates/intake (library)", 380, 330, 760, 260, OURS)
mods = [("model", "Document, Status, Invoice, LineItem"), ("validate", "check(&Invoice) -> problems"), ("extract", "Converse request, tool schema, normalize"),
        ("store", "keys, conditional transitions, idempotency"), ("webhook", "sign / verify HMAC-SHA256"), ("lib", "aws() config from env")]
mids = [p.box(f"<b>{n}</b><br>{d}", 400 + (i % 3) * 245, 370 + (i // 3) * 100, 225, 70, OURS) for i, (n, d) in enumerate(mods)]
lams = ["api", "starter", "extract-text", "extract-fields", "validate", "store", "notifier"]
lids = [p.box(f"lambdas/{n}", 60 + i * 200, 130, 170, 50, OURS, bold=True) for i, n in enumerate(lams)]
for li, ms in [(0, [3, 0]), (1, [3]), (3, [2]), (4, [1]), (5, [3]), (6, [4, 3])]:
    for m in ms:
        p.arrow(lids[li], mids[m], "", dashed=True)
p.text("Dependencies: lambda_runtime 1.5, lambda_http 1.3, aws_lambda_events 1.2, aws-sdk-* (s3, dynamodb, sfn, eventbridge, bedrockruntime), pdf-extract, hmac + sha2", 60, 640, 1300, 30, 12)
pages.append(p)

# ---------- 8. ERD ----------
p = Page("erd", "8 ERD (single table)", 1400, 700)
p.title("DynamoDB single-table design", "PK = TENANT#<tenant>; every access is by key, no scans")
p.table("Document  SK = DOC#<id>", ["id (uuid v7)", "filename, s3_key", "status: awaiting_upload | processing | extracted | needs_review | failed", "fields (map), problems (list), error", "model, input_tokens, output_tokens", "created_at, updated_at"], 80, 120, DATA, 420)
p.table("Idempotency  SK = IDEM#<key>", ["document_id", "expires_at (TTL, 24 h)"], 580, 120, DATA, 280)
p.table("Webhook  SK = HOOK", ["url", "secret", "updated_at"], 580, 300, DATA, 280)
p.table("Access patterns", ["create doc: put DOC# + IDEM# (attribute_not_exists)", "get doc: GetItem DOC#", "status change: UpdateItem with condition on status", "webhook: GetItem HOOK"], 940, 120, OURS, 400)
pages.append(p)

# ---------- 9. State machines ----------
p = Page("sm", "9 State machines", 1400, 640)
p.title("Document status", "Every move is a conditional write; a replay cannot move a document backwards")
d0 = p.dot(50, 215)
aw = p.state("awaiting_upload", 120, 200, EXT)
pr = p.state("processing", 400, 200, OURS)
ex = p.state("extracted", 700, 100, DATA)
nr = p.state("needs_review", 700, 220, EXT)
fa = p.state("failed", 700, 340, RED)
p.arrow(d0, aw, "POST /documents")
p.arrow(aw, pr, "PDF uploaded (starter)")
p.arrow(pr, ex, "all checks pass")
p.arrow(pr, nr, "checks found problems")
p.arrow(pr, fa, "no text / model error after retries")
p.text("Workflow steps: ExtractText, ExtractFields, Validate, Store. Each has Retry (2 s, backoff 2, 3 attempts) and Catch to Store with the error.", 120, 470, 1100, 30, 12)
pages.append(p)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text('<mxfile host="generate_diagrams.py">' + "".join(pg.xml() for pg in pages) + "</mxfile>\n", encoding="utf-8")
print(f"{OUT}: {len(pages)} pages")
