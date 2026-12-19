#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

if [[ "${1:-}" == "--architecture" ]]; then
  bash "$ROOT/scripts/quality/architecture.sh" frontend 2>&1 | tee "$LOG_DIR/frontend-architecture.log"
  exit "${PIPESTATUS[0]}"
fi

cd "$ROOT/frontend"
npx tsc --noEmit 2>&1 | tee "$LOG_DIR/frontend-typecheck.log"
npm run build 2>&1 | tee "$LOG_DIR/frontend-build.log"
npm run bundle-budget 2>&1 | tee "$LOG_DIR/frontend-bundle-budget.log"
