#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"
find_uv

log_dir="$ROOT/logs"
if [[ "$DB_UV_BIN" == *.exe ]] && command -v wslpath >/dev/null 2>&1; then
  log_dir="$(wslpath -w "$log_dir")"
fi

cd "$ROOT/backend"
"$DB_UV_BIN" run python -m app.core.log_sanitizer "$log_dir" \
  2>&1 | tee "$ROOT/logs/log-redaction.log"
exit "${PIPESTATUS[0]}"
