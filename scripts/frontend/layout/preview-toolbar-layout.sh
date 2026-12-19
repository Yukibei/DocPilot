#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

bash "$ROOT/scripts/frontend/stop.sh" >/dev/null 2>&1 || true
nohup bash "$ROOT/scripts/frontend/start.sh" >"$LOG_DIR/preview-toolbar-layout-server.log" 2>&1 &
trap 'bash "$ROOT/scripts/frontend/stop.sh" >/dev/null 2>&1 || true' EXIT
check_ready() {
  if command -v curl.exe >/dev/null 2>&1; then
    curl.exe -fsS http://127.0.0.1:5173 >/dev/null 2>&1
  else
    curl -fsS http://127.0.0.1:5173 >/dev/null 2>&1
  fi
}
for _ in {1..100}; do
  if check_ready; then break; fi
  sleep 0.1
done
if ! check_ready; then
  echo "前端服务未就绪，请检查日志：$LOG_DIR/preview-toolbar-layout-server.log" >&2
  exit 1
fi

cd "$ROOT"
npx --yes --package playwright node frontend/tests/preview-toolbar-layout.mjs \
  2>&1 | tee "$LOG_DIR/frontend-preview-toolbar-layout.log"
