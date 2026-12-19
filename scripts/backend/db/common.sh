#!/usr/bin/env bash

DB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DB_LOG_DIR="$DB_ROOT/logs"
DB_ENV_FILE="$DB_ROOT/deploy/compose/.env"
mkdir -p "$DB_LOG_DIR"

load_database_env() {
  if [[ ! -f "$DB_ENV_FILE" ]]; then
    echo "错误：缺少 deploy/compose/.env，请先运行 bash scripts/infra/init-env.sh。" >&2
    return 2
  fi
  set -a
  source "$DB_ENV_FILE"
  set +a
  local variable value
  for variable in APP_ENV POSTGRES_HOST POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_PORT; do
    value="${!variable:-}"
    value="${value%$'\r'}"
    printf -v "$variable" '%s' "$value"
    export "$variable"
    if [[ -z "$value" ]]; then
      echo "错误：数据库环境变量缺失或为空：$variable。" >&2
      return 3
    fi
  done
  if [[ ! "$POSTGRES_PORT" =~ ^[0-9]+$ ]] || (( POSTGRES_PORT < 1 || POSTGRES_PORT > 65535 )); then
    echo "错误：POSTGRES_PORT 必须是有效端口。" >&2
    return 4
  fi
  export DATABASE_URL="postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}"
  if [[ ":${WSLENV:-}:" != *":DATABASE_URL:"* ]]; then
    WSLENV="${WSLENV:+$WSLENV:}DATABASE_URL"
  fi
  export WSLENV
}

require_destructive_confirmation() {
  if [[ "${1:-}" != "--yes" ]]; then
    echo "错误：危险数据库操作必须显式传入 --yes。" >&2
    return 10
  fi
}

validate_safe_database_target() {
  if [[ "$APP_ENV" != "development" && "$APP_ENV" != "test" ]]; then
    echo "错误：仅 APP_ENV=development/test 允许危险数据库操作。" >&2
    return 11
  fi
  if [[ "$POSTGRES_HOST" != "127.0.0.1" && "$POSTGRES_HOST" != "localhost" ]]; then
    echo "错误：危险数据库操作仅允许本机 PostgreSQL。" >&2
    return 12
  fi
  if [[ "$POSTGRES_DB" != "docpilot" ]]; then
    echo "错误：危险数据库操作仅允许 docpilot 数据库。" >&2
    return 13
  fi
}

print_safe_database_target() {
  printf '数据库目标：host=%s port=%s db=%s user=%s app_env=%s\n' \
    "$POSTGRES_HOST" "$POSTGRES_PORT" "$POSTGRES_DB" "$POSTGRES_USER" "$APP_ENV"
}

find_uv() {
  DB_UV_BIN="${UV_BIN:-}"
  if [[ -z "$DB_UV_BIN" ]]; then
    if command -v uv >/dev/null 2>&1; then
      DB_UV_BIN="uv"
    elif command -v uv.exe >/dev/null 2>&1; then
      DB_UV_BIN="uv.exe"
    fi
  fi
  if [[ -z "$DB_UV_BIN" ]] || ! command -v "$DB_UV_BIN" >/dev/null 2>&1; then
    echo "错误：未检测到 uv 或 uv.exe，无法执行数据库操作。" >&2
    return 1
  fi
}

load_database_env_logged() {
  local error_file="$DB_LOG_DIR/.database-env-error.$$"
  if load_database_env 2>"$error_file"; then
    rm -f "$error_file"
    return 0
  else
    local status=$?
  fi
  tee -a "$DB_LOG_DIR/backend-migration.log" <"$error_file" >&2
  rm -f "$error_file"
  return "$status"
}

validate_safe_database_target_logged() {
  local error_file="$DB_LOG_DIR/.database-target-error.$$"
  if validate_safe_database_target 2>"$error_file"; then
    rm -f "$error_file"
    return 0
  else
    local status=$?
  fi
  tee -a "$DB_LOG_DIR/backend-migration.log" <"$error_file" >&2
  rm -f "$error_file"
  return "$status"
}
