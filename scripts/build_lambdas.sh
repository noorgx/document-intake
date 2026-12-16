#!/bin/sh
# Builds every Lambda with cargo-lambda (zig, glibc 2.17 target: runs on provided.al2023) into dist/<name>.zip.
set -eu
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD:/src" -v d5-cargo:/usr/local/cargo/registry -v d5-cl-target:/src/target -w /src ghcr.io/cargo-lambda/cargo-lambda:latest \
  sh -c 'cargo lambda build --release --x86-64 --output-format zip && mkdir -p dist && for d in target/lambda/*/; do cp "$d/bootstrap.zip" "dist/$(basename "$d").zip"; done'
ls -la dist/*.zip
