#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
ROOT="$DB_ROOT"
LOG_DIR="$DB_LOG_DIR"
SEED_MODULE="$ROOT/backend/migrations/seed/identity.py"

require_destructive_confirmation "${1:-}" || exit 1
shift
load_database_env_logged || exit 1
validate_safe_database_target_logged || exit 1
print_safe_database_target | tee -a "$LOG_DIR/backend-migration.log"

if [[ ! -f "$SEED_MODULE" ]]; then
  echo "错误：身份种子模块不存在。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi
has_email=false
for argument in "$@"; do
  [[ "$argument" == "--admin-email" || "$argument" == --admin-email=* ]] && has_email=true
  if [[ "$argument" == "--admin-password" || "$argument" == --admin-password=* ]]; then
    echo "错误：禁止通过 --admin-password 传递密码；请使用 DOCPILOT_ADMIN_PASSWORD 或标准输入。" | tee -a "$LOG_DIR/backend-migration.log" >&2
    exit 2
  fi
done
if [[ -z "${DOCPILOT_ADMIN_EMAIL:-}" && "$has_email" != true ]]; then
  echo "错误：必须通过 DOCPILOT_ADMIN_EMAIL 或 --admin-email 提供管理员邮箱。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 2
fi
if ! find_uv 2>/dev/null; then
  echo "错误：未检测到 uv 或 uv.exe，无法初始化开发数据。" | tee -a "$LOG_DIR/backend-migration.log" >&2
  exit 1
fi

cd "$ROOT/backend"
"$DB_UV_BIN" run python -m migrations.seed.identity "$@" 2>&1 | tee -a "$LOG_DIR/backend-migration.log"
exit "${PIPESTATUS[0]}"
