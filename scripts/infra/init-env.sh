#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ENV_FILE="$ROOT/deploy/compose/.env"
LOG_DIR="$ROOT/logs"
mkdir -p "$(dirname "$ENV_FILE")" "$LOG_DIR"

if [[ -f "$ENV_FILE" && "${1:-}" != "--force" ]]; then
  echo "错误：deploy/compose/.env 已存在；如需轮换请显式使用 --force。" >&2
  exit 2
fi

random_hex() {
  od -An -N 24 -tx1 /dev/urandom | tr -d ' \n'
}

umask 077
temporary_file="$ENV_FILE.tmp.$$"
trap 'rm -f "$temporary_file"' EXIT
postgres_password="$(random_hex)"
redis_password="$(random_hex)"
minio_password="$(random_hex)"

printf '%s\n' \
  'APP_ENV=development' \
  'POSTGRES_HOST=127.0.0.1' \
  'POSTGRES_DB=docpilot' \
  'POSTGRES_USER=docpilot' \
  "POSTGRES_PASSWORD=$postgres_password" \
  'POSTGRES_PORT=15432' \
  "REDIS_PASSWORD=$redis_password" \
  'REDIS_PORT=16379' \
  'MINIO_ROOT_USER=docpilot' \
  "MINIO_ROOT_PASSWORD=$minio_password" \
  'MINIO_BUCKET=docpilot' \
  'MINIO_API_PORT=19000' \
  'MINIO_CONSOLE_PORT=19001' > "$temporary_file"

mv -f "$temporary_file" "$ENV_FILE"
trap - EXIT
unset postgres_password redis_password minio_password
echo "已生成 deploy/compose/.env；凭据未写入控制台或日志。" | tee -a "$LOG_DIR/infra.log"
