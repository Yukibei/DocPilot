#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
ROOT="$DB_ROOT"
LOG_DIR="$DB_LOG_DIR"

if [[ ! -f "$ROOT/backend/alembic.ini" ]]; then
  echo "错误：数据库迁移配置 backend/alembic.ini 尚未实现，无法执行迁移。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi

if ! find_uv 2>/dev/null; then
  echo "错误：未检测到 uv 或 uv.exe，无法执行数据库迁移。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi
load_database_env_logged || exit 1

cd "$ROOT/backend"
"$DB_UV_BIN" run alembic upgrade head 2>&1 | tee -a "$LOG_DIR/backend-migration.log"
exit "${PIPESTATUS[0]}"
