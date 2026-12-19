#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
REPORT_DIR="$ROOT/backend/workspace/knowledge/reports"
LOG_FILE="$LOG_DIR/inspect.log"
REPORT_FILE="$REPORT_DIR/source-inspection.json"
WINDOWS_DEFAULT_SOURCE='C:\tmp\yq-mvp\source-normalized.docx'

mkdir -p "$LOG_DIR" "$REPORT_DIR"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

to_shell_path() {
  local input_path="$1"
  if command -v wslpath >/dev/null 2>&1 && [[ "$input_path" =~ ^[A-Za-z]:[\\/] ]]; then
    wslpath -u "$input_path"
    return
  fi
  printf '%s\n' "$input_path"
}

SOURCE_FOR_SHELL="$(to_shell_path "${1:-$WINDOWS_DEFAULT_SOURCE}")"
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

if [[ ! -f "$SOURCE_FOR_SHELL" ]]; then
  printf '错误：找不到标准化 DOCX：%s\n' "$SOURCE_FOR_SHELL" | tee -a "$LOG_FILE" >&2
  exit 1
fi

cd "$ROOT/backend"
if ! PYTHON_PLATFORM="$("$UV_BIN" run python -c 'import sys; print(sys.platform)')"; then
  printf '错误：无法确认 uv 实际启动的 Python 运行时。\n' | tee -a "$LOG_FILE" >&2
  exit 1
fi
PYTHON_PLATFORM="${PYTHON_PLATFORM//$'\r'/}"

to_python_path() {
  local input_path="$1"
  if [[ "$PYTHON_PLATFORM" == "win32" ]] && command -v wslpath >/dev/null 2>&1; then
    wslpath -w "$input_path"
    return
  fi
  printf '%s\n' "$input_path"
}

SOURCE_FOR_PYTHON="$(to_python_path "$SOURCE_FOR_SHELL")"
LOG_FILE_FOR_PYTHON="$(to_python_path "$LOG_FILE")"
REPORT_FILE_FOR_PYTHON="$(to_python_path "$REPORT_FILE")"

"$UV_BIN" run python -m app.modules.knowledge.ingestion.inspection \
  --source "$SOURCE_FOR_PYTHON" \
  --log-file "$LOG_FILE_FOR_PYTHON" \
  --report-file "$REPORT_FILE_FOR_PYTHON"
