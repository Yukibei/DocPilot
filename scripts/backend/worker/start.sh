#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
LOG_DIR="$ROOT/logs"
PID_FILE="$LOG_DIR/backend-worker.pid"
COMMAND_FILE="$LOG_DIR/backend-worker.command"
WORKER_MODULE="$ROOT/backend/app/modules/tasks/worker.py"
mkdir -p "$LOG_DIR"
for variable in DATABASE_URL REDIS_URL STORAGE_ENDPOINT_URL MINIO_ROOT_USER MINIO_ROOT_PASSWORD \
  RUN_INFRA_INTEGRATION WORKER_TEST_HEALTH_DELAY_SECONDS WORKER_STALE_SECONDS \
  TASK_QUEUE_KEY; do
  if [[ ":${WSLENV:-}:" != *":$variable:"* ]]; then
    WSLENV="${WSLENV:+$WSLENV:}$variable"
  fi
done
export WSLENV

if [[ ! -f "$WORKER_MODULE" ]]; then
  echo "错误：持久化任务 Worker 尚未实现，无法启动。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "错误：Worker 已在运行。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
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
  echo "错误：未检测到 uv 或 uv.exe，无法启动 Worker。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi

COMMON_SCRIPT="$ROOT/scripts/backend/db/common.sh"
if [[ -f "$COMMON_SCRIPT" ]]; then
  source "$COMMON_SCRIPT"
  EXPLICIT_DATABASE_URL="${DATABASE_URL:-}"
  EXPLICIT_REDIS_URL="${REDIS_URL:-}"
  if [[ -z "$EXPLICIT_DATABASE_URL" || -z "$EXPLICIT_REDIS_URL" || -z "${STORAGE_ENDPOINT_URL:-}" ]]; then
    load_database_env_logged || exit 1
  fi
  if [[ -n "$EXPLICIT_DATABASE_URL" ]]; then export DATABASE_URL="$EXPLICIT_DATABASE_URL"; fi
  if [[ -z "${REDIS_URL:-}" ]]; then export REDIS_URL="redis://:${REDIS_PASSWORD}@127.0.0.1:${REDIS_PORT}/0"; fi
  if [[ -n "$EXPLICIT_REDIS_URL" ]]; then export REDIS_URL="$EXPLICIT_REDIS_URL"; fi
  if [[ -z "${STORAGE_ENDPOINT_URL:-}" ]]; then export STORAGE_ENDPOINT_URL="http://127.0.0.1:${MINIO_API_PORT}"; fi
fi

cd "$ROOT/backend"
nohup "$UV_BIN" run python -m app.modules.tasks.worker >> "$LOG_DIR/backend-worker.log" 2>&1 &
echo "$!" > "$PID_FILE"
echo "app.modules.tasks.worker" > "$COMMAND_FILE"
PID="$!"
for _ in {1..10}; do
  if ! kill -0 "$PID" 2>/dev/null; then
    STATUS=0
    wait "$PID" || STATUS="$?"
    rm -f "$PID_FILE" "$COMMAND_FILE"
    echo "错误：Worker 启动后异常退出，退出码：$STATUS。" | tee -a "$LOG_DIR/backend-worker.log" >&2
    if [[ "$STATUS" -eq 0 ]]; then
      exit 1
    fi
    exit "$STATUS"
  fi
  sleep 0.1
done
echo "Worker 已启动，进程号：$PID" | tee -a "$LOG_DIR/backend-worker.log"
