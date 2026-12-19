import type { DashboardStatus, DashboardSummary } from '../types'

interface DashboardStatusStripProps {
  summary: DashboardSummary
  status: DashboardStatus
}

export function DashboardStatusStrip({ summary, status }: DashboardStatusStripProps) {
  const value = (count: number) => (status === 'loading' ? '—' : String(count).padStart(2, '0'))
  const stats = summary.activity_stats
  const weeklyEdits = stats?.weekly_edits ?? summary.recent_documents.length
  const polishCount = stats?.polish_count ?? 0
  const copyCount = stats?.copy_count ?? 0
  const running = summary.editing_tasks.filter(item => item.status === 'running').length

  return <section data-testid="dashboard-status-strip" className="dashboard-status-strip" aria-label="工作台状态概览">
    <div><strong>{value(running)}</strong><span>进行中任务</span></div>
    <div><strong>{value(summary.pending_approvals.length)}</strong><span>待审批</span></div>
    <div><strong>{value(weeklyEdits)}</strong><span>本周边聊边改</span></div>
    <div><strong>{value(copyCount)}</strong><span>跨文档复制</span></div>
    <div><strong>{value(polishCount)}</strong><span>AI 润色</span></div>
  </section>
}
