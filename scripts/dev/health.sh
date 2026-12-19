#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
BACKEND_PORT="${DOC_PILOT_BACKEND_PORT:-${TENDER_PREVIEW_BACKEND_PORT:-8001}}"
FRONTEND_PORT="${DOC_PILOT_FRONTEND_PORT:-5173}"
QDRANT_PORT="${QDRANT_PORT:-16333}"
mkdir -p "$LOG_DIR"

{
  if command -v curl.exe >/dev/null 2>&1; then
    echo "[backend]"
    curl.exe -fsS "http://127.0.0.1:${BACKEND_PORT}/api/health"
    echo
    echo "[sessions]"
    curl.exe -fsS -o NUL -w "HTTP %{http_code}\n" "http://127.0.0.1:${BACKEND_PORT}/api/sessions"
    echo "[frontend]"
    curl.exe -fsSI "http://127.0.0.1:${FRONTEND_PORT}" | head -n 1
    echo "[qdrant]"
    curl.exe -fsS -o NUL -w "HTTP %{http_code}\n" "http://127.0.0.1:${QDRANT_PORT}/healthz" \
      || echo "不可用：知识库检索与生成将无法工作"
    echo "[knowledge]"
    curl.exe -fsS "http://127.0.0.1:${BACKEND_PORT}/api/v2/knowledge/stats" \
      || echo "不可用：知识库未就绪，检查 PostgreSQL 与向量索引"
    echo
  elif command -v powershell.exe >/dev/null 2>&1; then
    DOC_PILOT_BACKEND_PORT="$BACKEND_PORT" DOC_PILOT_FRONTEND_PORT="$FRONTEND_PORT" \
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '
$ErrorActionPreference = "Stop"
$backend = "http://127.0.0.1:" + $env:DOC_PILOT_BACKEND_PORT
$frontend = "http://127.0.0.1:" + $env:DOC_PILOT_FRONTEND_PORT
Write-Output "[backend]"
(Invoke-WebRequest -UseBasicParsing ($backend + "/api/health") -TimeoutSec 10).Content
Write-Output "[sessions]"
$sessionsResp = Invoke-WebRequest -UseBasicParsing ($backend + "/api/sessions") -TimeoutSec 10
Write-Output ("HTTP " + [int]$sessionsResp.StatusCode)
Write-Output "[frontend]"
$resp = Invoke-WebRequest -UseBasicParsing $frontend -TimeoutSec 10
Write-Output ("HTTP " + [int]$resp.StatusCode)
'
  else
    echo "错误：未找到 curl 或 powershell.exe，无法执行健康检查。" >&2
    exit 1
  fi
} 2>&1 | tee "$LOG_DIR/health-check.log"
