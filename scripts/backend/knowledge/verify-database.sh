#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/database-verify.log"

mkdir -p "$LOG_DIR"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
load_database_env_logged
find_uv

cd "$ROOT/backend"
LOG_FILE_FOR_PYTHON="$LOG_FILE"
if [[ "$($DB_UV_BIN run python -c 'import sys; print(sys.platform)' | tr -d '\r')" == "win32" ]] && command -v wslpath >/dev/null 2>&1; then
  LOG_FILE_FOR_PYTHON="$(wslpath -w "$LOG_FILE")"
fi

$DB_UV_BIN run python -m app.modules.knowledge.ingestion.verify_database \
  --log-file "$LOG_FILE_FOR_PYTHON"

