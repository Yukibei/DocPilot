#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
SOURCE="${1:?用法：bash scripts/backend/knowledge/inspect-tender.sh <招标文件路径>}"
LOG_DIR="$ROOT/logs/knowledge"
mkdir -p "$LOG_DIR"

cd "$ROOT/backend"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

UV_BIN="${UV_BIN:-uv}"
command -v "$UV_BIN" >/dev/null 2>&1 || UV_BIN="uv.exe"
"$UV_BIN" run python -m app.modules.knowledge.intake.tender_inspection \
  --source "$SOURCE" 2>&1 | tee "$LOG_DIR/tender-inspection.log"
