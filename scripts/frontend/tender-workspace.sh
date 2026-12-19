#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/logs" "$ROOT/output/playwright"
cd "$ROOT/frontend"
npm run tender-workspace 2>&1 | tee "$ROOT/logs/tender-workspace-browser.log"
exit "${PIPESTATUS[0]}"
