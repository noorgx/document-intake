# 0004. Rust on Lambda with cargo-lambda

Date: 2026-12-16. Status: accepted.

## Decision
- **Runtime:** `provided.al2023`, arm64 in production. Rust on Lambda has been generally available since November 2025.
- **Build:** the cargo-lambda Docker image (zig, glibc 2.17 target), because a binary built on a newer Debian image needs a newer glibc than Amazon Linux 2023 has.
- **Layout:** one crate (`crates/intake`) holds the model, validation, extraction, DynamoDB access and webhook signing. Each Lambda is a thin `main.rs`.
- **Package names:** each binary keeps its package name. If every binary is named `bootstrap`, cargo-lambda writes all of them to one folder and only the last one survives (found while building).
