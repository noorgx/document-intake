# 0003. Field extraction: Converse with one tool, checked by arithmetic

Date: 2026-12-16. Status: accepted.

## Decision
- **Model call:** Bedrock Converse with one tool, `record_invoice`, whose input schema is the invoice, and tool choice `auto`. The current Claude models (Opus 5.5, Sonnet 5.5) reject a forced tool choice. Floci's proxy translates tool use, so the same code runs locally.
- **Normalization:** numbers that arrive as strings ("1,234.50", "€12.00") are normalized before parsing.
- **Checks:** the model's output is never trusted. Line items must add up to the subtotal, subtotal plus tax must equal the total (within 1.5 cents), dates must parse with the due date on or after the issue date, and required fields must be present. Any problem stores the document as `needs_review`, with the reasons.
- **Model:** `us.anthropic.claude-haiku-5-5` by default (an inference profile id). One invoice is about 1,000 input and 300 output tokens.
