#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
SNAPSHOT_DIR="$ROOT/backend/workspace/knowledge/snapshots"
MANIFEST_DIR="$ROOT/backend/workspace/knowledge/manifests"
LOG_FILE="$LOG_DIR/manifest.log"
SOURCE_FILE='C:\tmp\yq-mvp\source-normalized.docx'
CHUNKS_FILE="$SNAPSHOT_DIR/source-normalized.chunks.jsonl"
TAGGED_FILE="$SNAPSHOT_DIR/source-normalized.tagged.jsonl"
OUTPUT_FILE="$MANIFEST_DIR/knowledge-manifest.json"

mkdir -p "$LOG_DIR" "$MANIFEST_DIR"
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

to_shell_path() {
  local input_path="$1"
  if command -v wslpath >/dev/null 2>&1 && [[ "$input_path" =~ ^[A-Za-z]:[\\/] ]]; then
    wslpath -u "$input_path"
    return
  fi
  printf '%s\n' "$input_path"
}

SOURCE_FOR_SHELL="$(to_shell_path "$SOURCE_FILE")"
if [[ ! -f "$SOURCE_FOR_SHELL" || ! -f "$CHUNKS_FILE" || ! -f "$TAGGED_FILE" ]]; then
  printf '错误：源文件、原始快照或标签快照缺失。\n' | tee -a "$LOG_FILE" >&2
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

SOURCE_FOR_PYTHON="$(to_python_path "$SOURCE_FOR_SHELL")"
CHUNKS_FOR_PYTHON="$(to_python_path "$CHUNKS_FILE")"
TAGGED_FOR_PYTHON="$(to_python_path "$TAGGED_FILE")"
OUTPUT_FOR_PYTHON="$(to_python_path "$OUTPUT_FILE")"
LOG_FILE_FOR_PYTHON="$(to_python_path "$LOG_FILE")"

$UV_BIN run python -m app.modules.knowledge.ingestion.manifest \
  --source "$SOURCE_FOR_PYTHON" \
  --chunks "$CHUNKS_FOR_PYTHON" \
  --tagged "$TAGGED_FOR_PYTHON" \
  --output "$OUTPUT_FOR_PYTHON" \
  --log-file "$LOG_FILE_FOR_PYTHON"
