#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LOG_DIR="$ROOT/logs/knowledge"
LOG_FILE="$LOG_DIR/embedding-check.log"

mkdir -p "$LOG_DIR"
cd "$ROOT/backend"

UV_BIN="${UV_BIN:-}"
if [[ -z "$UV_BIN" ]]; then
  if command -v uv >/dev/null 2>&1; then
    UV_BIN="uv"
  elif command -v uv.exe >/dev/null 2>&1; then
    UV_BIN="uv.exe"
  else
    printf '错误：未检测到 uv 或 uv.exe。\n' | tee -a "$LOG_FILE" >&2
    exit 1
  fi
fi

"$UV_BIN" run python -c '
from fastembed import TextEmbedding

model = TextEmbedding(model_name="BAAI/bge-small-zh-v1.5")
vector = next(model.embed(["钢结构防腐涂装设计年限为30年。"]))
if len(vector) != 512:
    raise SystemExit(f"错误：向量维度不是 512，而是 {len(vector)}")
print(f"Embedding 预热成功：维度={len(vector)}")
' 2>&1 | tee -a "$LOG_FILE"
