#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
BACKEND_PORT="${DOC_PILOT_BACKEND_PORT:-${TENDER_PREVIEW_BACKEND_PORT:-8001}}"
export DOC_PILOT_BACKEND_PORT="$BACKEND_PORT"
if [[ ":${WSLENV:-}:" != *":DOC_PILOT_BACKEND_PORT:"* ]]; then
  export WSLENV="${WSLENV:+$WSLENV:}DOC_PILOT_BACKEND_PORT"
fi
mkdir -p "$LOG_DIR"

{
  if command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '
$port = [int]$env:DOC_PILOT_BACKEND_PORT
$listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
if ($listeners.Count -eq 0) {
  Write-Output ("no backend listener on " + $port)
  exit 0
}
foreach ($listener in $listeners) {
  Stop-Process -Id $listener.OwningProcess -Force -ErrorAction SilentlyContinue
  Write-Output ("stopped backend pid " + $listener.OwningProcess)
}
'
  elif command -v lsof >/dev/null 2>&1; then
    lsof -ti "tcp:${BACKEND_PORT}" | xargs -r kill
  else
    echo "no supported port stop command found"
  fi
} 2>&1 | tee "$LOG_DIR/backend-stop.log"
