#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == "--config-only" ]]; then
  export INFRA_REQUIRE_DAEMON=0
fi
source "$(cd "$(dirname "$0")" && pwd)/common.sh"

run_logged compose config --quiet
if [[ "${1:-}" == "--config-only" ]]; then
  echo "Compose 配置有效。" | tee -a "$LOG_DIR/infra.log"
  exit 0
fi
run_logged compose ps

failed=0
for service in postgres redis minio qdrant; do
  container_id="$(compose ps -q "$service")"
  if [[ -z "$container_id" ]]; then
    echo "错误：$service 容器不存在。" | tee -a "$LOG_DIR/infra.log" >&2
    failed=1
    continue
  fi
  status="$($DOCKER_BIN inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id")"
  if [[ "$status" != "healthy" ]]; then
    echo "错误：$service 状态为 $status。" | tee -a "$LOG_DIR/infra.log" >&2
    failed=1
  else
    echo "$service: healthy" | tee -a "$LOG_DIR/infra.log"
  fi
done

exit "$failed"
