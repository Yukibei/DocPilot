#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
ROOT="$DB_ROOT"
LOG_DIR="$DB_LOG_DIR"

if [[ ! -f "$ROOT/backend/tests/integration/test_database_schema.py" ]]; then
  echo "错误：数据库结构检查尚未实现，无法验证迁移结果。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi

load_database_env_logged || exit 1
bash "$ROOT/scripts/backend/check.sh" --integration backend/tests/integration/test_database_schema.py 2>&1 | tee -a "$LOG_DIR/backend-migration.log"
exit "${PIPESTATUS[0]}"
