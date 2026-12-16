# 0002. Step Functions for the pipeline, SQS in front, EventBridge behind

Date: 2026-12-16. Status: accepted.

## Decision
- **S3 to SQS**, with a dead-letter queue after 3 receives. The starter Lambda reads the queue and starts a Standard workflow, using the document id as the execution name (a second start is rejected). It returns partial batch failures, so one bad record does not retry nine good ones.
- **Workflow steps:**
  1. extract text (pdf-extract)
  2. extract fields (Bedrock Converse)
  3. validate (arithmetic, dates, required fields)
  4. store
- **Retries:** each task has its own retries with backoff. Every failure is caught and stored as `failed` with the reason, so no document is left in `processing`.
- **Webhooks:** `store` publishes `DocumentProcessed` to EventBridge. A rule invokes the notifier, which signs the webhook with HMAC-SHA256. EventBridge retries up to 8 times within an hour, then sends the event to a dead-letter queue.
- **Status moves are conditional writes** (`processing` to `extracted`, `needs_review` or `failed`), so a replayed message or execution cannot overwrite a newer result.

## Rejected
- EventBridge Pipes from SQS to Step Functions: fire-and-forget only for Standard workflows, a 256 KB payload cap, and missing in most local emulators. The starter Lambda is 90 lines.
