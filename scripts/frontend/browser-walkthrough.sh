#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT"
npx --yes --package playwright node frontend/tests/browser-walkthrough.mjs \
  2>&1 | tee "$LOG_DIR/frontend-browser-walkthrough.log"
