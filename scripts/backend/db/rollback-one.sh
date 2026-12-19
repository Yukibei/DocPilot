#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
ROOT="$DB_ROOT"
LOG_DIR="$DB_LOG_DIR"

if [[ ! -f "$ROOT/backend/alembic.ini" ]]; then
  echo "错误：缺少数据库迁移配置 backend/alembic.ini。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi

require_destructive_confirmation "${1:-}" || exit 1
load_database_env_logged || exit 1
validate_safe_database_target_logged || exit 1
if ! find_uv 2>/dev/null; then
  echo "错误：未检测到 uv 或 uv.exe，无法回滚数据库迁移。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi
print_safe_database_target | tee -a "$LOG_DIR/backend-migration.log"

cd "$ROOT/backend"
"$DB_UV_BIN" run alembic downgrade -1 2>&1 | tee -a "$LOG_DIR/backend-migration.log"
exit "${PIPESTATUS[0]}"
