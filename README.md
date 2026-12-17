# Document Intake: invoice PDFs to checked JSON on AWS serverless, in Rust

Showcase project (not client work). Tenants upload invoice PDFs; the pipeline returns checked JSON.

- **Extraction:** seven Rust Lambdas extract the text and read the fields with Claude on Bedrock.
- **Checks:** arithmetic is verified; anything that does not add up goes to review instead of downstream.
- **Delivery:** results stored, then sent as a signed webhook.
- **Local stack:** Floci emulates AWS; 60 invoices end to end at 99.3% header fields.

![Review queue](docs/screenshots/2-documents.png)

## Results

All numbers from the local stack (Floci emulator, Lambdas in Docker). Model: qwen3.5:4b on a local GPU behind Floci's Bedrock proxy, a much smaller model than production's Claude Haiku 5.5. Corpus: 60 generated invoices, 3 layouts, ground truth in `corpus/invoices/truth.json`. Raw output: `artifacts/`.

**Extraction, 60 invoices end to end** (`scripts/e2e.py 60`)

| What | Number |
|---|---|
| Header fields correct (10 per invoice) | **99.3%** (596 of 600) |
| Invoices with every header field right | 56 of 60 |
| Sent to review by the checks | 23; **all 23** had a real misread (for example "Business cards, 500" read as quantity 500); 0 false alarms |
| Wrong but passed as extracted | 4 of 60: 2 left an optional field empty, 2 had a line count off while the totals still matched |
| Failed / stuck | 0 / 0 |
| Upload to result, 8 at a time | p50 39 s, p95 51 s (local 4B model; one GPU serves all 8) |
| Webhooks | 60 of 60 delivered, all HMAC signatures valid |
| Same Idempotency-Key twice | same document id, no second upload |
| No token | 401 from the JWT authorizer |
| Prompt change measured | first prompt 92.3% fields; describing the tax id and tax fields and requiring `tax`/`subtotal`: 99.3% (`artifacts/e2e-60-first-prompt.json` vs `e2e-60.json`) |

**API load** (`scripts/load_api.py 60 16`: POST /documents + GET, JWT checked on every call, no model)

| What | Number |
|---|---|
| Throughput | **147 requests/s**, 9,178 requests in 63 s, 16 workers |
| Errors | 0 |
| POST latency | p50 23 ms, p95 165 ms, p99 2.7 s (new Lambda containers starting) |
| GET latency | p50 18 ms, p95 144 ms |

**Cost per 1,000 invoices** (tokens measured: 822 in, 318 out per invoice; prices: Anthropic list, Bedrock bills separately)

| Item | USD |
|---|---|
| Claude Haiku 5.5 ($0.10 / $0.50 per M tokens) | 0.24 |
| Step Functions Standard (6 transitions) | 0.15 |
| Lambda (7 invocations, arm64) | 0.02 |
| S3, SQS, DynamoDB, EventBridge | < 0.01 |
| **Total** | **about 0.42** |

Tests: 7 Rust unit tests (validation rules, failure reasons), the 60-invoice run above, Terraform validate.

## What testing found

1. **The first prompt read 92.3% of fields.** Describing the tax id and tax fields and requiring `tax`/`subtotal` raised it to 99.3% (`artifacts/e2e-60-first-prompt.json` vs `e2e-60.json`).
2. **The checks caught every real misread.** 23 invoices went to review, all 23 had a real misread (for example "Business cards, 500" read as quantity 500); 0 false alarms.
3. **4 of 60 were wrong but passed:** 2 left an optional field empty, 2 had a line count off while the totals still matched.

## How it works

Stack: Rust (lambda_runtime, aws-sdk-*) · API Gateway HTTP API + Cognito JWT · S3 · SQS + DLQ · Step Functions · DynamoDB single table · EventBridge · Bedrock Converse (Claude Haiku 5.5) · React 19 + shadcn/ui · Terraform (aws ~> 6.75) · Floci for the whole stack locally

1. `POST /documents` with an `Idempotency-Key` returns a document id and a presigned S3 URL (15 minutes). The PDF never passes through a Lambda.
2. S3 sends `ObjectCreated` to SQS. The starter Lambda moves the document from `awaiting_upload` to `processing` with a conditional write and starts the workflow with the document id as the execution name, so a duplicate message cannot start a second run.
3. Step Functions: **extract text** (pdf-extract), **extract fields** (Bedrock Converse with one tool, `record_invoice`), **validate**, **store**. Each step retries with backoff; every failure is caught and stored as `failed` with a readable reason.
4. Validation: line amounts = quantity x unit price, lines add up to the subtotal, subtotal + tax = total (1.5 cent tolerance), dates parse, due date not before issue date. Any problem: `needs_review`, with the reasons.
5. `store` writes the result only if the document is still `processing`, then publishes `DocumentProcessed`. EventBridge invokes the notifier, which POSTs the result signed with the tenant's secret (`x-intake-signature`, HMAC-SHA256). EventBridge retries 8 times within an hour, then dead-letters.

Tenancy: the tenant comes from the `custom:tenant` claim in the Cognito ID token, never from the request. Every DynamoDB key starts with `TENANT#`.

Repo map:

```
crates/intake/     model, validate, extract (Converse), store (DynamoDB), webhook (HMAC)
lambdas/           api, starter, extract-text, extract-fields, validate, store, notifier
infra/             statemachine.asl.json (used by Terraform and the local deploy)
deploy/terraform/  the AWS stack
scripts/           build, local deploy, e2e, load test, invoice generator, webhook sink, diagrams
web/               review UI (React 19, shadcn/ui, Vite)
```

Diagram source is generated by `scripts/generate_diagrams.py`.

## Screenshots

<!-- gallery:screenshots:start -->
4 screenshots from local runs (showcase, not client data).

<table>
<tr><td width="50%" valign="top"><a href="docs/screenshots/1-sign-in.png"><img src="docs/screenshots/1-sign-in.png" alt="Sign in"></a><br><sub>Sign in</sub></td><td width="50%" valign="top"><a href="docs/screenshots/2-documents.png"><img src="docs/screenshots/2-documents.png" alt="Review queue: documents"></a><br><sub>Review queue: documents</sub></td></tr>
<tr><td width="50%" valign="top"><a href="docs/screenshots/3-extracted.png"><img src="docs/screenshots/3-extracted.png" alt="Extracted invoice fields"></a><br><sub>Extracted invoice fields</sub></td><td width="50%" valign="top"><a href="docs/screenshots/4-needs-review.png"><img src="docs/screenshots/4-needs-review.png" alt="Needs review: a check failed"></a><br><sub>Needs review: a check failed</sub></td></tr>
</table>
<!-- gallery:screenshots:end -->

## Architecture

<!-- gallery:architecture:start -->
Nine draw.io diagrams; source in `docs/diagrams/architecture.drawio`. Click for full size.

<table>
<tr><td width="33%" valign="top"><a href="docs/diagrams/1-context.png"><img src="docs/diagrams/1-context.png" alt="1. System context"></a><br><sub>1. System context</sub></td><td width="33%" valign="top"><a href="docs/diagrams/2-containers.png"><img src="docs/diagrams/2-containers.png" alt="2. Containers"></a><br><sub>2. Containers</sub></td><td width="33%" valign="top"><a href="docs/diagrams/3-deployment.png"><img src="docs/diagrams/3-deployment.png" alt="3. Deployment (AWS)"></a><br><sub>3. Deployment (AWS)</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/4-data-flow.png"><img src="docs/diagrams/4-data-flow.png" alt="4. Data flow"></a><br><sub>4. Data flow</sub></td><td width="33%" valign="top"><a href="docs/diagrams/5-sequence.png"><img src="docs/diagrams/5-sequence.png" alt="5. Sequence: upload to webhook"></a><br><sub>5. Sequence: upload to webhook</sub></td><td width="33%" valign="top"><a href="docs/diagrams/6-use-cases.png"><img src="docs/diagrams/6-use-cases.png" alt="6. Use cases"></a><br><sub>6. Use cases</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/7-modules.png"><img src="docs/diagrams/7-modules.png" alt="7. Modules"></a><br><sub>7. Modules</sub></td><td width="33%" valign="top"><a href="docs/diagrams/8-data-model.png"><img src="docs/diagrams/8-data-model.png" alt="8. ERD (single table)"></a><br><sub>8. ERD (single table)</sub></td><td width="33%" valign="top"><a href="docs/diagrams/9-state-machines.png"><img src="docs/diagrams/9-state-machines.png" alt="9. State machines"></a><br><sub>9. State machines</sub></td></tr>
</table>
<!-- gallery:architecture:end -->

## Run it

Needs Docker and an NVIDIA GPU for the local model (CI uses a fake model instead).

```sh
sh scripts/build_lambdas.sh                       # cargo-lambda in Docker -> dist/*.zip
docker compose --profile llm up -d                # Floci, Ollama (qwen3.5:4b), model shim, webhook sink
sh scripts/deploy_local.sh                        # S3, SQS, DynamoDB, Cognito, API, Step Functions, EventBridge
uv run --no-project --with boto3 python scripts/e2e.py 60   # upload, wait, score -> artifacts/e2e.json
cd web && npm ci && npm run dev                   # http://localhost:5191, demo user in .env.example
```

Without a GPU: `docker compose --profile ci up -d aws fake-llm webhook-sink` runs the same pipeline with a regex stand-in for the model.

## Cloud version

```sh
cd deploy/terraform
terraform init
terraform apply -var github_repository=<owner>/document-intake -var alarm_email=<you> -var 'web_origins=["https://<ui host>"]'
```

Outputs: `api_url`, `user_pool_id`, `client_id`, `deploy_role_arn`. Build the UI with `VITE_API_URL`, `VITE_COGNITO_ENDPOINT=https://cognito-idp.<region>.amazonaws.com/` and `VITE_CLIENT_ID`. Users need the `custom:tenant` attribute, set by an admin.

## Decisions

<!-- gallery:decisions:start -->
- [0001. Local AWS: Floci, not LocalStack](docs/adr/0001-local-aws-floci.md)
- [0002. Step Functions for the pipeline, SQS in front, EventBridge behind](docs/adr/0002-step-functions-workflow.md)
- [0003. Field extraction: Converse with one tool, checked by arithmetic](docs/adr/0003-extraction-with-tool-use.md)
- [0004. Rust on Lambda with cargo-lambda](docs/adr/0004-rust-on-lambda.md)
<!-- gallery:decisions:end -->

## Limits

- PDFs with a text layer only. Scanned invoices fail with `NoText`; Textract or a vision model call would be the next step.
- Local latency is the 4B model on one GPU, not Bedrock.
- Corpus is generated (3 layouts). Real invoices vary more.
- The review UI shows and filters results; correcting a field and re-approving is not built.

### Todo (needs the owner)

- AWS account, Bedrock model access for Claude Haiku 5.5, then `terraform apply` (cost above; idle cost near $0 apart from CloudWatch).
- GitHub Actions billing, so `.github/workflows/ci.yml` runs.
- A measured run on Claude Haiku 5.5 to replace the local model's numbers.
