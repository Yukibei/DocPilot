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
  UV_BIN="uv.exe"
fi

{
  "$UV_BIN" run python tests/smoke_store.py
  "$UV_BIN" run python tests/smoke_llm_fallback.py
  "$UV_BIN" run python tests/smoke_executor.py
  "$UV_BIN" run python tests/smoke_insert_table.py
  "$UV_BIN" run python tests/smoke_anchor_ambiguity.py
  "$UV_BIN" run python tests/smoke_template_fill.py
  "$UV_BIN" run python tests/smoke_track_changes.py
  "$UV_BIN" run python tests/smoke_step_rollback.py
  "$UV_BIN" run python tests/smoke_image_insert.py
  "$UV_BIN" run python tests/smoke_enhancements.py
  "$UV_BIN" run python tests/smoke_complex_tables.py
  "$UV_BIN" run python tests/smoke_header_footer.py
  "$UV_BIN" run python tests/smoke_planner_parallel_tools.py
  "$UV_BIN" run python tests/smoke_track_changes_enhanced.py
  "$UV_BIN" run python tests/smoke_formula.py
  "$UV_BIN" run python tests/smoke_toc_fields.py
  "$UV_BIN" run python tests/smoke_footnote_infra.py
  "$UV_BIN" run python tests/smoke_academic_refs.py
} 2>&1 | tee "$LOG_DIR/backend-smoke.log"
