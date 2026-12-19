#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/scripts/backend/db/common.sh"
mkdir -p "$ROOT/logs"
find_uv

dry_run=0
for argument in "$@"; do
  if [[ "$argument" == "--dry-run" ]]; then
    dry_run=1
  fi
done
if (( dry_run == 0 )); then
  load_database_env
fi

cd "$ROOT/backend"
"$DB_UV_BIN" run python -m app.migrations.legacy_workspace "$@" 2>&1 | tee "$ROOT/logs/legacy-import.log"
exit "${PIPESTATUS[0]}"
