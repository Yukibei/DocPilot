#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/qdrant-init.log"
QDRANT_PORT="${QDRANT_PORT:-16333}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:${QDRANT_PORT}}"
COLLECTIONS=(
  "docpilot_knowledge_chunks_v1"
  "docpilot_knowledge_media_v1"
)

mkdir -p "$LOG_DIR"

if ! curl.exe -fsS "$QDRANT_URL/healthz" >/dev/null; then
  printf '错误：Qdrant 未健康运行：%s\n' "$QDRANT_URL" | tee -a "$LOG_FILE" >&2
  exit 1
fi

for collection in "${COLLECTIONS[@]}"; do
  printf '开始初始化 Qdrant 集合：%s\n' "$collection" | tee -a "$LOG_FILE"
  if existing_response="$(curl.exe -fsS "$QDRANT_URL/collections/$collection" 2>/dev/null)"; then
    if ! printf '%s' "$existing_response" | grep -Eq '"size"[[:space:]]*:[[:space:]]*512'; then
      printf '错误：现有集合向量维度不是 512，拒绝继续。\n' | tee -a "$LOG_FILE" >&2
      exit 1
    fi
    if ! printf '%s' "$existing_response" | grep -Eq '"distance"[[:space:]]*:[[:space:]]*"Cosine"'; then
      printf '错误：现有集合距离不是 Cosine，拒绝继续。\n' | tee -a "$LOG_FILE" >&2
      exit 1
    fi
    printf '集合已存在且配置正确，复用现有集合。\n' | tee -a "$LOG_FILE"
  else
    curl.exe -fsS -X PUT "$QDRANT_URL/collections/$collection" \
      -H 'Content-Type: application/json' \
      --data-binary '{"vectors":{"size":512,"distance":"Cosine"}}' \
      | tee -a "$LOG_FILE"
    printf '\n' | tee -a "$LOG_FILE"
  fi
  curl.exe -fsS "$QDRANT_URL/collections/$collection" | tee -a "$LOG_FILE"
  printf '\n' | tee -a "$LOG_FILE"
done
printf '\n集合初始化完成。\n' | tee -a "$LOG_FILE"
