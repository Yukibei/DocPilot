#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
LOG_DIR="$ROOT/logs"
PID_FILE="$LOG_DIR/backend-worker.pid"
COMMAND_FILE="$LOG_DIR/backend-worker.command"
WORKER_MODULE="$ROOT/backend/app/modules/tasks/worker.py"
mkdir -p "$LOG_DIR"

if [[ ! -f "$WORKER_MODULE" ]]; then
  echo "错误：持久化任务 Worker 尚未实现，无法检查运行状态。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
if [[ ! -f "$PID_FILE" ]]; then
  echo "错误：Worker 当前未运行。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
PID="$(cat "$PID_FILE")"
if [[ ! "$PID" =~ ^[0-9]+$ ]] || ! kill -0 "$PID" 2>/dev/null; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程不存在，已清理过期记录。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
if [[ ! -f "$COMMAND_FILE" ]] || [[ "$(cat "$COMMAND_FILE")" != "app.modules.tasks.worker" ]]; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程身份记录不匹配。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi
PROCESS_ARGS="$(ps -p "$PID" -o args= 2>/dev/null || true)"
if [[ "$PROCESS_ARGS" != *"app.modules.tasks.worker"* ]]; then
  rm -f "$PID_FILE" "$COMMAND_FILE"
  echo "错误：Worker 进程参数不匹配。" | tee -a "$LOG_DIR/backend-worker.log" >&2
  exit 1
fi

echo "Worker 运行正常，进程号：$PID" | tee -a "$LOG_DIR/backend-worker.log"
