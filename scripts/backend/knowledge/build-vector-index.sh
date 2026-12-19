#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/vector-index.log"
QDRANT_PORT="${QDRANT_PORT:-16333}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:${QDRANT_PORT}}"

mkdir -p "$LOG_DIR"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
load_database_env_logged
find_uv

if ! curl.exe -fsS "$QDRANT_URL/healthz" >/dev/null; then
  printf '错误：Qdrant 未健康运行：%s\n' "$QDRANT_URL" | tee -a "$LOG_FILE" >&2
  exit 1
fi

cd "$ROOT/backend"
LOG_FILE_FOR_PYTHON="$LOG_FILE"
if [[ "$($DB_UV_BIN run python -c 'import sys; print(sys.platform)' | tr -d '\r')" == "win32" ]] && command -v wslpath >/dev/null 2>&1; then
  LOG_FILE_FOR_PYTHON="$(wslpath -w "$LOG_FILE")"
fi

$DB_UV_BIN run python -m app.modules.knowledge.indexing.vector_index \
  --log-file "$LOG_FILE_FOR_PYTHON" \
  --qdrant-url "$QDRANT_URL" \
  --batch-size 64
