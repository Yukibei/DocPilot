#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
SNAPSHOT_DIR="$ROOT/backend/workspace/knowledge/snapshots"
LOG_FILE="$LOG_DIR/tagging.log"
SOURCE_FILE="$SNAPSHOT_DIR/source-normalized.chunks.jsonl"
OUTPUT_FILE="$SNAPSHOT_DIR/source-normalized.tagged.jsonl"

mkdir -p "$LOG_DIR" "$SNAPSHOT_DIR"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

UV_BIN="${UV_BIN:-}"
if [[ -z "$UV_BIN" ]]; then
  if command -v uv >/dev/null 2>&1; then
    UV_BIN="uv"
  elif command -v uv.exe >/dev/null 2>&1; then
    UV_BIN="uv.exe"
  else
    printf '错误：未检测到 uv 或 uv.exe。\n' | tee -a "$LOG_FILE" >&2
    exit 1
  fi
fi

if [[ ! -f "$SOURCE_FILE" ]]; then
  printf '错误：找不到切片快照：%s\n' "$SOURCE_FILE" | tee -a "$LOG_FILE" >&2
  exit 1
fi

cd "$ROOT/backend"
PYTHON_PLATFORM="$($UV_BIN run python -c 'import sys; print(sys.platform)' | tr -d '\r')"

to_python_path() {
  local input_path="$1"
  if [[ "$PYTHON_PLATFORM" == "win32" ]] && command -v wslpath >/dev/null 2>&1; then
    wslpath -w "$input_path"
    return
  fi
  printf '%s\n' "$input_path"
}

SOURCE_FOR_PYTHON="$(to_python_path "$SOURCE_FILE")"
OUTPUT_FOR_PYTHON="$(to_python_path "$OUTPUT_FILE")"
LOG_FILE_FOR_PYTHON="$(to_python_path "$LOG_FILE")"

$UV_BIN run python -m app.modules.knowledge.ingestion.tagging \
  --source-snapshot "$SOURCE_FOR_PYTHON" \
  --output "$OUTPUT_FOR_PYTHON" \
  --log-file "$LOG_FILE_FOR_PYTHON"
