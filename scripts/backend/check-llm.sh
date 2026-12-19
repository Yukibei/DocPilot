#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT/backend"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

UV_BIN="${UV_BIN:-uv}"
if ! command -v "$UV_BIN" >/dev/null 2>&1; then
  UV_BIN="uv.exe"
fi

"$UV_BIN" run python - <<'PY' 2>&1 | tee "$LOG_DIR/backend-llm-check.log"
import json

from app.config import settings
from app.services import llm

data = llm.chat_json(
    [
        {"role": "system", "content": "你只返回 JSON 对象，不要解释。"},
        {"role": "user", "content": "请返回 {\"ok\": true}"},
    ],
    temperature=0,
    model=settings.openai_model,
)
print(json.dumps({
    "model": settings.openai_model,
    "base_url": settings.openai_base_url,
    "response": data,
}, ensure_ascii=False))
PY
