#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"

LOG_DIR="$ROOT/logs/knowledge"
SNAPSHOT_DIR="$ROOT/backend/workspace/knowledge/snapshots"
MANIFEST_DIR="$ROOT/backend/workspace/knowledge/manifests"
LOG_FILE="$LOG_DIR/database-import.log"
SNAPSHOT_NAME="source-normalized"
CHUNKS_FILE="$SNAPSHOT_DIR/$SNAPSHOT_NAME.chunks.jsonl"
TAGGED_FILE="$SNAPSHOT_DIR/$SNAPSHOT_NAME.tagged.jsonl"
MANIFEST_FILE="$MANIFEST_DIR/knowledge-manifest.json"

mkdir -p "$LOG_DIR"
if [[ $# -ne 1 || -z "$1" ]]; then
  printf '用法：bash %s <与知识库快照匹配的源文件路径>\n' "$0" | tee -a "$LOG_FILE" >&2
  exit 2
fi
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
load_database_env_logged
find_uv

to_shell_path() {
  local input_path="$1"
  if command -v wslpath >/dev/null 2>&1 && [[ "$input_path" =~ ^[A-Za-z]:[\\/] ]]; then
    wslpath -u "$input_path"
    return
  fi
  printf '%s\n' "$input_path"
}

SOURCE_FOR_SHELL="$(to_shell_path "$1")"
for required_file in "$SOURCE_FOR_SHELL" "$CHUNKS_FILE" "$TAGGED_FILE" "$MANIFEST_FILE"; do
  if [[ ! -f "$required_file" ]]; then
    printf '错误：缺少导入文件：%s\n' "$required_file" | tee -a "$LOG_FILE" >&2
    exit 1
  fi
done

SOURCE_FOR_SHELL="$(realpath -- "$SOURCE_FOR_SHELL")"
# 清单同时校验文件名和内容，恢复时保留原文件及清单不变。
if [[ "$(basename -- "$SOURCE_FOR_SHELL")" != "$SNAPSHOT_NAME.docx" ]]; then
  import_dir="$(mktemp -d "$SNAPSHOT_DIR/import.XXXXXXXX")"
  trap 'rm -f -- "$import_dir/$SNAPSHOT_NAME.docx"; rmdir -- "$import_dir"' EXIT
  cp -- "$SOURCE_FOR_SHELL" "$import_dir/$SNAPSHOT_NAME.docx"
  SOURCE_FOR_SHELL="$import_dir/$SNAPSHOT_NAME.docx"
fi

cd "$ROOT/backend"
PYTHON_PLATFORM="$($DB_UV_BIN run python -c 'import sys; print(sys.platform)' | tr -d '\r')"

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
MANIFEST_FOR_PYTHON="$(to_python_path "$MANIFEST_FILE")"
LOG_FILE_FOR_PYTHON="$(to_python_path "$LOG_FILE")"

$DB_UV_BIN run python -m app.modules.knowledge.ingestion.database_import \
  --source "$SOURCE_FOR_PYTHON" \
  --chunks "$CHUNKS_FOR_PYTHON" \
  --tagged "$TAGGED_FOR_PYTHON" \
  --manifest "$MANIFEST_FOR_PYTHON" \
  --log-file "$LOG_FILE_FOR_PYTHON"
