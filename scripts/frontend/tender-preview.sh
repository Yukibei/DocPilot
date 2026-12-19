#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/frontend"
npx --yes --package playwright node tests/tender-preview.mjs \
  2>&1 | tee "$LOG_DIR/frontend-tender-preview.log"
