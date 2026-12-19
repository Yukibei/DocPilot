#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

if [[ "${1:-}" == "--architecture" ]]; then
  bash "$ROOT/scripts/quality/architecture.sh" backend 2>&1 | tee "$LOG_DIR/backend-architecture.log"
  exit "${PIPESTATUS[0]}"
fi

if [[ "${1:-}" == "--test" || "${1:-}" == "--integration" ]]; then
  check_mode="$1"
  shift
  if [[ "$#" -eq 0 ]]; then
    echo "错误：$check_mode 后必须提供测试文件或测试目录。" | tee "$LOG_DIR/backend-check.log" >&2
    exit 2
  fi
  if [[ "$check_mode" == "--integration" ]]; then
    export RUN_INFRA_INTEGRATION=1
    database_common="$ROOT/scripts/backend/db/common.sh"
    if [[ -f "$database_common" ]]; then
      source "$database_common"
    else
      DB_ENV_FILE="$ROOT/deploy/compose/.env"
    fi
    if [[ -f "$DB_ENV_FILE" ]] && {
      [[ -z "${REDIS_URL:-}" ]] || [[ -z "${STORAGE_ENDPOINT_URL:-}" ]] ||
      [[ -z "${MINIO_ROOT_USER:-}" ]] || [[ -z "${MINIO_ROOT_PASSWORD:-}" ]];
    }; then
      explicit_database_url="${DATABASE_URL:-}"
      explicit_redis_url="${REDIS_URL:-}"
      explicit_storage_url="${STORAGE_ENDPOINT_URL:-}"
      set -a
      source "$DB_ENV_FILE"
      set +a
      [[ -z "$explicit_database_url" ]] || export DATABASE_URL="$explicit_database_url"
      [[ -z "$explicit_redis_url" ]] || export REDIS_URL="$explicit_redis_url"
      [[ -z "$explicit_storage_url" ]] || export STORAGE_ENDPOINT_URL="$explicit_storage_url"
    fi
    if [[ -z "${DATABASE_URL:-}" ]]; then
      database_error_file="$LOG_DIR/.backend-check-database-error.$$"
      if load_database_env 2>"$database_error_file"; then
        rm -f "$database_error_file"
      else
        status=$?
        tee "$LOG_DIR/backend-check.log" <"$database_error_file" >&2
        rm -f "$database_error_file"
        exit "$status"
      fi
    fi
    if [[ -z "${REDIS_URL:-}" ]]; then
      if [[ -n "${REDIS_PASSWORD:-}" && -n "${REDIS_PORT:-}" ]]; then
        export REDIS_URL="redis://:${REDIS_PASSWORD}@127.0.0.1:${REDIS_PORT}/0"
      fi
    fi
    if [[ -z "${STORAGE_ENDPOINT_URL:-}" && -n "${MINIO_API_PORT:-}" ]]; then
      export STORAGE_ENDPOINT_URL="http://127.0.0.1:${MINIO_API_PORT}"
    fi
    integration_env_vars=(
      RUN_INFRA_INTEGRATION DATABASE_URL REDIS_URL STORAGE_ENDPOINT_URL
      MINIO_ROOT_USER MINIO_ROOT_PASSWORD NO_PROXY no_proxy
    )
    for variable in "${integration_env_vars[@]}"; do
      if [[ ":${WSLENV:-}:" != *":$variable:"* ]]; then
        WSLENV="${WSLENV:+$WSLENV:}$variable"
      fi
    done
    export WSLENV
  fi
fi

UV_BIN="${UV_BIN:-}"
if [[ -z "$UV_BIN" ]]; then
  if command -v uv >/dev/null 2>&1; then
    UV_BIN="uv"
  elif command -v uv.exe >/dev/null 2>&1; then
    UV_BIN="uv.exe"
  fi
fi
if [[ -z "$UV_BIN" ]] || ! command -v "$UV_BIN" >/dev/null 2>&1; then
  echo "错误：未检测到 uv 或 uv.exe，无法执行后端检查。" | tee "$LOG_DIR/backend-check.log" >&2
  exit 1
fi

cd "$ROOT/backend"

if [[ "${check_mode:-}" == "--test" || "${check_mode:-}" == "--integration" ]]; then
  test_targets=()
  for target in "$@"; do
    test_targets+=("${target#backend/}")
  done
  "$UV_BIN" run --with pytest python -m pytest "${test_targets[@]}" 2>&1 | tee "$LOG_DIR/backend-check.log"
  exit "${PIPESTATUS[0]}"
fi

"$UV_BIN" run python -m compileall app tests 2>&1 | tee "$LOG_DIR/backend-check.log"
