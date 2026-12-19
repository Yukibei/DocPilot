#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
LOG_DIR="$ROOT/logs"
PID_FILE="$LOG_DIR/backend-worker.pid"
COMMAND_FILE="$LOG_DIR/backend-worker.command"
WORKER_MODULE="$ROOT/backend/app/modules/tasks/worker.py"
mkdir -p "$LOG_DIR"

if [[ ! -f "$WORKER_MODULE" ]]; then
  echo "错误：持久化任务 Worker 尚未实现，无法停止。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
if [[ ! -f "$PID_FILE" ]]; then
  rm -f "$COMMAND_FILE"
  echo "错误：未找到 Worker 进程记录，无法停止。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi

PID="$(cat "$PID_FILE")"
if [[ ! "$PID" =~ ^[0-9]+$ ]] || ! kill -0 "$PID" 2>/dev/null; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程不存在，已清理过期进程记录。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
if [[ ! -f "$COMMAND_FILE" ]] || [[ "$(cat "$COMMAND_FILE")" != "app.modules.tasks.worker" ]]; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程身份不匹配，已清理陈旧进程记录且未终止进程。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi

PROCESS_ARGS="$(ps -p "$PID" -o args= 2>/dev/null || true)"
if [[ "$PROCESS_ARGS" != *"app.modules.tasks.worker"* ]]; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程身份不匹配，已清理陈旧进程记录且未终止进程。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi

kill -TERM "$PID"
for _ in {1..20}; do
  if ! kill -0 "$PID" 2>/dev/null; then
    rm -f "$PID_FILE" "$COMMAND_FILE"
    echo "Worker 已停止。" | tee -a "$LOG_DIR/backend-worker.log"
    exit 0
  fi
  PROCESS_STATE="$(ps -p "$PID" -o stat= 2>/dev/null || true)"
  if [[ -z "$PROCESS_STATE" ]] || [[ "$PROCESS_STATE" == Z* ]]; then
    rm -f "$PID_FILE" "$COMMAND_FILE"
    echo "Worker 已停止。" | tee -a "$LOG_DIR/backend-worker.log"
    exit 0
  fi
  sleep 0.1
done

echo "错误：Worker 停止超时，保留进程记录以便继续排查。" | tee -a "$LOG_DIR/backend-worker.log" >&2
exit 1
