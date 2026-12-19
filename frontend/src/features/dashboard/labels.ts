import type { DocumentWorkState, TaskStatus } from './types'

export const taskStatusLabel: Record<TaskStatus, string> = {
  queued: '排队中',
  claimed: '已领取',
  running: '运行中',
  succeeded: '已完成',
  failed: '失败',
  cancelled: '已取消',
}

export const taskTypeLabel: Record<string, string> = {
  document_ai_edit: '边聊边改',
  document_export: '导出预览',
  health_probe: '健康检查',
}

export const documentStateLabel: Record<DocumentWorkState, string> = {
  edited: '刚改完',
  polished: '已润色',
  structured: '已结构化',
  merged: '已合并',
  exported: '已导出',
  recent: '最近修改',
}

export function formatRelativeTime(value: string): string {
  const delta = Date.now() - new Date(value).getTime()
  if (Number.isNaN(delta)) return '—'
  const minutes = Math.max(0, Math.floor(delta / 60_000))
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} 小时前`
  const days = Math.floor(hours / 24)
  if (days < 7) return `${days} 天前`
  return new Date(value).toLocaleDateString('zh-CN')
}

export function resolveTaskTitle(taskType: string, displayTitle?: string): string {
  if (displayTitle) return displayTitle
  return taskTypeLabel[taskType] ?? taskType
}
