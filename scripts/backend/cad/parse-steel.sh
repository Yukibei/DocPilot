#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
INPUT_DIR="${1:-$ROOT/tmp/cad-02/samples}"
WORKSPACE="${2:-$ROOT/tmp/cad-02/runs/$(date +%Y%m%d-%H%M%S)}"
CONVERTER="${3:-${CAD_ODA_CONVERTER:-}}"
LOG_DIR="$ROOT/logs/cad"
cd "$ROOT/backend"
mkdir -p "$LOG_DIR" "$WORKSPACE"

if [[ -z "$CONVERTER" ]]; then
  echo "错误：请通过第三个参数或 CAD_ODA_CONVERTER 指定 ODAFileConverter.exe。" >&2
  exit 1
fi

runtime_path() {
  if command -v powershell.exe >/dev/null 2>&1 && [[ "$1" == /* ]]; then
    wslpath -w "$1"
  else
    printf '%s\n' "$1"
  fi
}

INPUT_RUNTIME="$(runtime_path "$INPUT_DIR")"
WORKSPACE_RUNTIME="$(runtime_path "$WORKSPACE")"
CONVERTER_RUNTIME="$(runtime_path "$CONVERTER")"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export UV_PROJECT_ENVIRONMENT=".venv"

UV_BIN="${UV_BIN:-uv}"
if ! command -v "$UV_BIN" >/dev/null 2>&1; then
  UV_BIN="uv.exe"
fi

"$UV_BIN" run python -m app.modules.knowledge.cad.cli \
  --input "$INPUT_RUNTIME" \
  --workspace "$WORKSPACE_RUNTIME" \
  --converter "$CONVERTER_RUNTIME" \
  2>&1 | tee "$LOG_DIR/steel-parser.log"
exit "${PIPESTATUS[0]}"
