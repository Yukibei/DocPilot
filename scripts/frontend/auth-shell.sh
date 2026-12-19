#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
export PLAYWRIGHT_EXECUTABLE_PATH="${PLAYWRIGHT_EXECUTABLE_PATH:-C:\Program Files\Google\Chrome\Application\chrome.exe}"
bash "$ROOT/scripts/frontend/stop.sh" >/dev/null 2>&1 || true
nohup bash "$ROOT/scripts/frontend/start.sh" >"$LOG_DIR/auth-shell-server.log" 2>&1 &
trap 'bash "$ROOT/scripts/frontend/stop.sh" >/dev/null 2>&1 || true' EXIT
for _ in {1..50}; do
  if curl -fsS http://127.0.0.1:5173 >/dev/null 2>&1; then break; fi
  sleep 0.1
done
cd "$ROOT/frontend"
npm run auth-shell 2>&1 | tee "$LOG_DIR/frontend-auth-shell.log"
