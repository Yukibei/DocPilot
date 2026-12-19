#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="$ROOT/logs"
LOG_FILE="$LOG_DIR/enterprise-acceptance.log"
mkdir -p "$LOG_DIR"
: > "$LOG_FILE"

run_step() {
  local title="$1"
  shift
  printf '\n[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$title" | tee -a "$LOG_FILE"
  set +e
  "$@" 2>&1 | tee -a "$LOG_FILE"
  local status="${PIPESTATUS[0]}"
  set -e
  if (( status != 0 )); then
    echo "验收失败：$title" | tee -a "$LOG_FILE" >&2
    return "$status"
  fi
}

run_step "基础设施健康" bash "$ROOT/scripts/infra/health.sh"
run_step "数据库迁移检查" bash "$ROOT/scripts/backend/db/check.sh"
run_step "后端单元测试" bash "$ROOT/scripts/backend/check.sh" --test \
  backend/tests/core backend/tests/test_logging_config.py
run_step "后端集成测试" bash "$ROOT/scripts/backend/check.sh" --integration backend/tests/integration
run_step "后端架构检查" bash "$ROOT/scripts/backend/check.sh" --architecture
run_step "前端类型、构建与分包" bash "$ROOT/scripts/frontend/check.sh"
run_step "前端架构检查" bash "$ROOT/scripts/frontend/check.sh" --architecture
run_step "认证浏览器回归" bash "$ROOT/scripts/frontend/auth-shell.sh"
run_step "空间切换回归" bash "$ROOT/scripts/frontend/enterprise/space-switching.sh"
run_step "企业工作台回归" bash "$ROOT/scripts/frontend/enterprise/dashboard-shell.sh"
run_step "任务与审批业务页回归" bash "$ROOT/scripts/frontend/enterprise/operations-pages.sh"
run_step "旧编辑器路由回归" bash "$ROOT/scripts/frontend/legacy-editor-route.sh"
run_step "聊天输入布局回归" bash "$ROOT/scripts/frontend/layout/chat-input-layout.sh"
run_step "左侧栏布局回归" bash "$ROOT/scripts/frontend/layout/left-panel-layout.sh"
run_step "预览工具栏回归" bash "$ROOT/scripts/frontend/layout/preview-toolbar-layout.sh"
run_step "敏感日志扫描" bash "$ROOT/scripts/quality/sensitive-log-scan.sh"

echo "第一批企业基础平台统一验收通过。" | tee -a "$LOG_FILE"
