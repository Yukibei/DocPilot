import { Alert, Skeleton } from 'antd'
import { formatRelativeTime, resolveTaskTitle, taskStatusLabel } from '../labels'
import type { DashboardStatus, DashboardSummary } from '../types'

interface ActionRailProps {
  summary: DashboardSummary
  status: DashboardStatus
  onOpenTasks?: () => void
  onOpenApprovals?: () => void
}

export function ActionRail({ summary, status, onOpenTasks, onOpenApprovals }: ActionRailProps) {
  const failedCount = summary.editing_tasks.filter(item => item.status === 'failed').length
  let content = <>
    <button type="button" className="action-rail-group is-clickable" onClick={onOpenApprovals}>
      <strong>{summary.pending_approvals.length}</strong>
      <h3>审批请求</h3>
      <p>
        {summary.pending_approvals[0]
          ? `${summary.pending_approvals[0].submitted_by_display_name ?? '同事'} · ${summary.pending_approvals[0].change_summary ?? summary.pending_approvals[0].document_title ?? '待审版本'}`
          : '进入审批中心查看版本变更'}
      </p>
    </button>
    <button type="button" className="action-rail-group is-clickable" onClick={onOpenTasks}>
      <strong>{failedCount}</strong>
      <h3>失败任务</h3>
      <p>{failedCount ? '需要检查后重新执行' : '暂无失败，任务链路畅通'}</p>
    </button>
    <div className="action-rail-tasks">
      {summary.editing_tasks.length === 0
        ? <div className="action-rail-empty">暂无进行中的编辑任务</div>
        : summary.editing_tasks.map(item => (
          <div key={item.task_id}>
            <span>{resolveTaskTitle(item.task_type, item.display_title)}</span>
            <b className={`is-${item.status}`}>{taskStatusLabel[item.status]} · {item.progress}%</b>
          </div>
        ))}
    </div>
    <div className="action-rail-feed">
      <h3>空间动态</h3>
      {summary.notifications.length === 0
        ? <p>今日暂无新动态</p>
        : <ul>
          {summary.notifications.slice(0, 4).map(item => (
            <li key={item.notification_id}>
              <span>{item.title}</span>
              <time dateTime={item.created_at}>{formatRelativeTime(item.created_at)}</time>
            </li>
          ))}
        </ul>}
    </div>
  </>

  if (status === 'loading') content = <Skeleton active paragraph={{ rows: 6 }} title={false} />
  if (status === 'error') content = <Alert type="error" showIcon title="加载失败" description="待处理信息暂不可用" />

  return <aside data-testid="dashboard-action-rail" className="dashboard-action-rail">
    <header>
      <h2>待处理</h2>
      <button type="button" onClick={onOpenTasks}>全部</button>
    </header>
    {content}
  </aside>
}
