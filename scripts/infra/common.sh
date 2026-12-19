#!/usr/bin/env bash

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
COMPOSE_FILE="$ROOT/deploy/compose/compose.yaml"
ENV_FILE="${INFRA_ENV_FILE:-$ROOT/deploy/compose/.env}"
DOCKER_BIN="${DOCKER_BIN:-docker}"
mkdir -p "$LOG_DIR"

if [[ ! -f "$COMPOSE_FILE" ]]; then
  echo "错误：缺少基础设施编排文件 $COMPOSE_FILE。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 1
fi
if [[ ! -f "$ENV_FILE" ]]; then
  echo "错误：缺少 deploy/compose/.env，请先运行 bash scripts/infra/init-env.sh。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 1
fi
if ! command -v "$DOCKER_BIN" >/dev/null 2>&1; then
  echo "错误：未检测到 Docker，无法管理基础设施。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 1
fi

COMPOSE_ARGUMENT="$COMPOSE_FILE"
ENV_ARGUMENT="$ENV_FILE"
if [[ "$DOCKER_BIN" == *.exe ]] && command -v wslpath >/dev/null 2>&1; then
  COMPOSE_ARGUMENT="$(wslpath -w "$COMPOSE_FILE")"
  ENV_ARGUMENT="$(wslpath -w "$ENV_FILE")"
fi
if [[ "${INFRA_REQUIRE_DAEMON:-1}" == "1" ]] && ! "$DOCKER_BIN" info >/dev/null 2>&1; then
  echo "错误：Docker 服务不可用，请先启动 Docker Desktop 或 Docker daemon。" | tee -a "$LOG_DIR/infra.log" >&2
  exit 1
fi

compose() {
  "$DOCKER_BIN" compose --env-file "$ENV_ARGUMENT" -f "$COMPOSE_ARGUMENT" "$@"
}

run_logged() {
  "$@" 2>&1 | tee -a "$LOG_DIR/infra.log"
  return "${PIPESTATUS[0]}"
}
