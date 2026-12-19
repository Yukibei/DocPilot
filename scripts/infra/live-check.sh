#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ENV_FILE="$ROOT/deploy/compose/.env"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "错误：缺少 deploy/compose/.env，请先运行 bash scripts/infra/init-env.sh。" >&2
  exit 2
fi

set -a
source "$ENV_FILE"
set +a

required_variables=(
  POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_PORT
  REDIS_PASSWORD REDIS_PORT MINIO_ROOT_USER MINIO_ROOT_PASSWORD MINIO_API_PORT
)
for variable in "${required_variables[@]}"; do
  value="${!variable:-}"
  value="${value%$'\r'}"
  printf -v "$variable" '%s' "$value"
  export "$variable"
  if [[ -z "$value" ]]; then
    echo "错误：环境变量缺失或为空：$variable。" >&2
    exit 3
  fi
done

for variable in POSTGRES_PORT REDIS_PORT MINIO_API_PORT; do
  value="${!variable}"
  if [[ ! "$value" =~ ^[0-9]+$ ]] || (( value < 1 || value > 65535 )); then
    echo "错误：环境变量格式无效：$variable 必须是有效端口。" >&2
    exit 4
  fi
done

for variable in POSTGRES_PASSWORD REDIS_PASSWORD MINIO_ROOT_PASSWORD; do
  value="${!variable}"
  if (( ${#value} < 32 )); then
    echo "错误：环境变量格式无效：$variable 长度不足。" >&2
    exit 5
  fi
done

export DATABASE_URL="postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@127.0.0.1:${POSTGRES_PORT}/${POSTGRES_DB}"
export REDIS_URL="redis://:${REDIS_PASSWORD}@127.0.0.1:${REDIS_PORT}/0"
export STORAGE_ENDPOINT_URL="http://127.0.0.1:${MINIO_API_PORT}"
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}localhost,127.0.0.1"
export no_proxy="$NO_PROXY"

bash "$ROOT/scripts/backend/check.sh" \
  --integration backend/tests/integration/test_infrastructure_health.py
cp "$LOG_DIR/backend-check.log" "$LOG_DIR/task3-live-green.log"
