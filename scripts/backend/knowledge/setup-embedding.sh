#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/embedding-setup.log"

mkdir -p "$LOG_DIR"
cd "$ROOT/backend"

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

printf '开始安装 Embedding 依赖。\n' | tee -a "$LOG_FILE"
"$UV_BIN" add 'fastembed>=0.3.6' 'qdrant-client>=1.14.2' 2>&1 | tee -a "$LOG_FILE"
printf '依赖安装完成。\n' | tee -a "$LOG_FILE"
