#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCOPE="${1:-}"
MAX_LINES=300
MAX_FILES=8

if [[ "$SCOPE" != "backend" && "$SCOPE" != "frontend" ]]; then
  echo "错误：架构检查只接受 backend 或 frontend。" >&2
  exit 2
fi

SOURCE_ROOT="$ROOT/$SCOPE"
if [[ ! -d "$SOURCE_ROOT" ]]; then
  echo "错误：架构检查目录不存在：$SCOPE。" >&2
  exit 3
fi

failed=0
scan_roots=()
density_roots=()
if [[ "$SCOPE" == "backend" ]]; then
  scan_roots=(
    "$SOURCE_ROOT/app/core"
    "$SOURCE_ROOT/app/infrastructure"
    "$SOURCE_ROOT/app/migrations/legacy_workspace"
    "$SOURCE_ROOT/app/modules"
    "$SOURCE_ROOT/tests/core"
    "$SOURCE_ROOT/tests/integration"
    "$SOURCE_ROOT/tests/operations"
    "$SOURCE_ROOT/tests/test_logging_config.py"
  )
  density_roots=(
    "$SOURCE_ROOT/app/core/config"
    "$SOURCE_ROOT/app/infrastructure/database"
    "$SOURCE_ROOT/app/infrastructure/queue"
    "$SOURCE_ROOT/app/infrastructure/storage"
    "$SOURCE_ROOT/app/migrations/legacy_workspace"
    "$SOURCE_ROOT/app/modules/dashboard"
    "$SOURCE_ROOT/app/modules/documents"
    "$SOURCE_ROOT/app/modules/identity"
    "$SOURCE_ROOT/app/modules/organizations"
    "$SOURCE_ROOT/app/modules/spaces"
    "$SOURCE_ROOT/app/modules/tasks"
    "$SOURCE_ROOT/tests/core"
    "$SOURCE_ROOT/tests/integration/infrastructure"
    "$SOURCE_ROOT/tests/integration/migrations"
    "$SOURCE_ROOT/tests/operations"
  )
else
  scan_roots=("$SOURCE_ROOT/src" "$SOURCE_ROOT/tests")
fi

is_dynamic_source() {
  case "$1" in
    *.py|*.ts|*.tsx|*.js|*.mjs) return 0 ;;
    *) return 1 ;;
  esac
}

is_excluded() {
  case "$1" in
    .venv/*|node_modules/*|dist/*|workspace/*|logs/*|__pycache__/*|*/.venv/*|*/node_modules/*|*/dist/*|*/workspace/*|*/logs/*|*/__pycache__/*) return 0 ;;
    *) return 1 ;;
  esac
}

scan_file() {
  local file="$1" scope_relative lines relative
  scope_relative="${file#"$SOURCE_ROOT/"}"
  if is_excluded "$scope_relative" || ! is_dynamic_source "$file"; then
    return
  fi
  lines="$(awk 'END { print NR }' "$file")"
  if (( lines > MAX_LINES )); then
    relative="${file#"$ROOT/"}"
    echo "错误：$relative 超过 300 行（当前 $lines 行）。" >&2
    failed=1
  fi
}

for scan_root in "${scan_roots[@]}"; do
  if [[ -f "$scan_root" ]]; then
    scan_file "$scan_root"
  elif [[ -d "$scan_root" ]]; then
    while IFS= read -r -d '' file; do
      scan_file "$file"
    done < <(find "$scan_root" -type f -print0)
  fi
done

check_directory() {
  local directory="$1" scope_relative count relative
  scope_relative="${directory#"$SOURCE_ROOT/"}"
  if is_excluded "$scope_relative/placeholder"; then
    return
  fi
  count=0
  while IFS= read -r -d '' file; do
    if is_dynamic_source "$file"; then
      count=$((count + 1))
    fi
  done < <(find "$directory" -maxdepth 1 -type f -print0)
  if (( count > MAX_FILES )); then
    relative="${directory#"$ROOT/"}"
    echo "错误：$relative 直属源文件超过 8 个（当前 $count 个）。" >&2
    failed=1
  fi
}

if [[ "$SCOPE" == "backend" ]]; then
  for directory in "${density_roots[@]}"; do
    [[ -d "$directory" ]] && check_directory "$directory"
  done
else
  while IFS= read -r -d '' directory; do
    check_directory "$directory"
  done < <(find "$SOURCE_ROOT" -type d -print0)
fi

if (( failed != 0 )); then
  exit 1
fi

echo "$SCOPE 架构检查通过。"
