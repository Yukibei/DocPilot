#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/backend"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"

UV_BIN="${UV_BIN:-uv}"
if ! command -v "$UV_BIN" >/dev/null 2>&1; then
  UV_BIN="uv.exe"
fi

"$UV_BIN" run python "../scripts/backend/editor_e2e.py" \
  2>&1 | tee "$LOG_DIR/backend-editor-e2e.log"
