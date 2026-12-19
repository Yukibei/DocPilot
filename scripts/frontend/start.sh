#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/frontend"
if [[ -n "${VITE_API_PROXY_TARGET:-}" && ":${WSLENV:-}:" != *":VITE_API_PROXY_TARGET:"* ]]; then
  export WSLENV="${WSLENV:+$WSLENV:}VITE_API_PROXY_TARGET"
fi
npm run dev -- --host 127.0.0.1 2>&1 | tee -a "$LOG_DIR/frontend-dev.log"
