#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"

if [[ ! -d "$LOG_DIR" ]]; then
  echo "敏感日志扫描通过：logs 目录不存在。"
  exit 0
fi
pattern='(-----BEGIN[[:space:]]+[^-]*PRIVATE KEY-----|Bearer[[:space:]]+[A-Za-z0-9._~-]{16,}|sk-[A-Za-z0-9_-]{16,}|(API[_-]?KEY|PASSWORD|TOKEN|SECRET)[[:space:]]*[:=][[:space:]]*[^[:space:]<*]{8,}|(postgresql|postgres|redis)://[^[:space:]:/]+:[^[:space:]@/]{4,}@)'
failed=0

while IFS= read -r -d '' file; do
  while IFS= read -r match; do
    [[ -z "$match" ]] && continue
    line_number="${match%%:*}"
    content="${match#*:}"
    if [[ "$content" == *"<请配置>"* || "$content" == *"REDACTED"* || "$content" == *"redacted"* || "$content" == *"***"* ]]; then
      continue
    fi
    relative="${file#"$ROOT/"}"
    echo "错误：发现疑似敏感日志：$relative:$line_number" >&2
    failed=1
  done < <(grep -aEni -- "$pattern" "$file" || true)
done < <(find "$LOG_DIR" -type f ! -name '*-red.log' \( -name '*.log' -o -name '*.json' -o -name '*.md' -o -name '*.txt' \) -print0)

if (( failed != 0 )); then
  exit 1
fi

echo "敏感日志扫描通过。"
