#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/backend"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

UV_BIN="${UV_BIN:-uv}"
if ! command -v "$UV_BIN" >/dev/null 2>&1; then
  if command -v uv.exe >/dev/null 2>&1; then
    UV_BIN="uv.exe"
  else
    echo "错误：未检测到 uv 或 uv.exe，无法初始化后端环境。" | tee "$LOG_DIR/setup-backend.log" >&2
    exit 1
  fi
fi

export UV_PROJECT_ENVIRONMENT=".venv"
"$UV_BIN" sync 2>&1 | tee "$LOG_DIR/setup-backend.log"
exit "${PIPESTATUS[0]}"
