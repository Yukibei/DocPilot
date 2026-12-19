#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
ROOT="$DB_ROOT"
LOG_DIR="$DB_LOG_DIR"
OUTPUT="$LOG_DIR/backend-migration-offline.sql"

find_uv || exit 1
load_database_env_logged || exit 1

cd "$ROOT/backend"
"$DB_UV_BIN" run alembic upgrade head --sql >"$OUTPUT" 2>"$LOG_DIR/backend-migration-offline.log"
status=$?
if (( status != 0 )); then
  cat "$LOG_DIR/backend-migration-offline.log" >&2
  exit "$status"
fi
echo "离线迁移 SQL 已生成：$OUTPUT"
