#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -lt 1 ]]; then
  printf '用法：bash scripts/backend/knowledge/generate.sh "编写需求" [输出文件名]\n' >&2
  exit 64
fi

REQUIREMENT="$1"
OUTPUT_NAME="${2:-知识库生成文档.docx}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/generate.log"
OUTPUT_DIR="$ROOT/backend/workspace/knowledge"
QDRANT_PORT="${QDRANT_PORT:-16333}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:${QDRANT_PORT}}"

mkdir -p "$LOG_DIR" "$OUTPUT_DIR"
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
OUTPUT_FOR_PYTHON="$OUTPUT_DIR/$OUTPUT_NAME"
if [[ "$($DB_UV_BIN run python -c 'import sys; print(sys.platform)' | tr -d '\r')" == "win32" ]] && command -v wslpath >/dev/null 2>&1; then
  LOG_FILE_FOR_PYTHON="$(wslpath -w "$LOG_FILE")"
  OUTPUT_FOR_PYTHON="$(wslpath -w "$OUTPUT_DIR/$OUTPUT_NAME")"
fi

$DB_UV_BIN run python -m app.modules.knowledge.generation.cli \
  --requirement "$REQUIREMENT" \
  --output "$OUTPUT_FOR_PYTHON" \
  --log-file "$LOG_FILE_FOR_PYTHON" \
  --qdrant-url "$QDRANT_URL" \
  --top-k 8
