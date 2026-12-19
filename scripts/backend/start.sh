#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/backend"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

COMMON_SCRIPT="$ROOT/scripts/backend/db/common.sh"
if [[ -z "${DATABASE_URL:-}" ]]; then
  source "$COMMON_SCRIPT"
  load_database_env_logged || exit 1
fi
for forwarded in DATABASE_URL PORT; do
  if [[ -n "${!forwarded:-}" && ":${WSLENV:-}:" != *":${forwarded}:"* ]]; then
    WSLENV="${WSLENV:+$WSLENV:}${forwarded}"
  fi
done
export DATABASE_URL WSLENV

UV_BIN="${UV_BIN:-uv}"
if ! command -v "$UV_BIN" >/dev/null 2>&1; then
  UV_BIN="uv.exe"
fi

"$UV_BIN" run python run.py 2>&1 | tee -a "$LOG_DIR/backend-dev.log"
