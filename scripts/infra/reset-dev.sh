#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 1 || "${1:-}" != "--yes" ]]; then
  echo "警告：此操作仅删除 DocPilot 开发 Compose 容器和命名卷；必须显式传入 --yes。" >&2
  exit 2
fi

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

expected_compose="$ROOT/deploy/compose/compose.yaml"
resolved_compose="$(cd "$(dirname "$COMPOSE_FILE")" && pwd)/$(basename "$COMPOSE_FILE")"
if [[ "$resolved_compose" != "$expected_compose" ]]; then
  echo "错误：Compose 文件目标不匹配，拒绝重置。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 3
fi

project_config="$(compose config --format json)"
if [[ "$project_config" != *'"name":"docpilot-infrastructure"'* && "$project_config" != *'"name": "docpilot-infrastructure"'* ]]; then
  echo "错误：Compose 项目标识不匹配，拒绝重置。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 4
fi

actual_services="$(compose config --services | LC_ALL=C sort)"
expected_services=$'minio\nminio-init\npostgres\nredis'
if [[ "$actual_services" != "$expected_services" ]]; then
  echo "错误：Compose 服务集合不匹配，拒绝重置。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 5
fi

echo "警告：即将删除 docpilot-infrastructure 的容器、网络和命名卷。" | tee -a "$LOG_DIR/infra.log"
run_logged compose down --volumes --remove-orphans
