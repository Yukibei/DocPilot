#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
FRONTEND_PORT="${DOC_PILOT_FRONTEND_PORT:-5173}"
export DOC_PILOT_FRONTEND_PORT="$FRONTEND_PORT"
if [[ ":${WSLENV:-}:" != *":DOC_PILOT_FRONTEND_PORT:"* ]]; then
  export WSLENV="${WSLENV:+$WSLENV:}DOC_PILOT_FRONTEND_PORT"
fi
mkdir -p "$LOG_DIR"

{
  if command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '
$port = [int]$env:DOC_PILOT_FRONTEND_PORT
$listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
if ($listeners.Count -eq 0) {
  Write-Output ("no frontend listener on " + $port)
  exit 0
}
foreach ($listener in $listeners) {
  Stop-Process -Id $listener.OwningProcess -Force -ErrorAction SilentlyContinue
  Write-Output ("stopped frontend pid " + $listener.OwningProcess)
}
'
  elif command -v lsof >/dev/null 2>&1; then
    lsof -ti "tcp:${FRONTEND_PORT}" | xargs -r kill
  else
    echo "no supported port stop command found"
  fi
} 2>&1 | tee "$LOG_DIR/frontend-stop.log"
