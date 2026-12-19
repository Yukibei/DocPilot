import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useSpace } from '../spaces/SpaceProvider'
import { dashboardApi } from './api'
import { withDashboardDemo } from './demoData'
import { ActionRail } from './components/ActionRail'
import { DashboardStatusStrip } from './components/DashboardStatusStrip'
import { QuickStartBar } from './components/QuickStartBar'
import { RecentDocumentsSection } from './components/RecentDocumentsSection'
import type { DashboardStatus, DashboardSummary } from './types'

const emptySummary: DashboardSummary = {
  recent_documents: [],
  pending_approvals: [],
  editing_tasks: [],
  favorite_spaces: [],
  notifications: [],
}

export default function DashboardPage() {
  const { currentSpace, loading: spacesLoading } = useSpace()
  const navigate = useNavigate()
  const [rawSummary, setRawSummary] = useState<DashboardSummary>(emptySummary)
  const [status, setStatus] = useState<DashboardStatus>('loading')

  useEffect(() => {
    if (!currentSpace) {
      if (!spacesLoading) setStatus('success')
      return
    }
    let active = true
    setStatus('loading')
    dashboardApi.summary(currentSpace.id).then(data => {
      if (!active) return
      setRawSummary(data)
      setStatus('success')
    }).catch(() => {
      if (active) setStatus('error')
    })
    return () => { active = false }
  }, [currentSpace, spacesLoading])

  const { summary } = useMemo(
    () => (status === 'success' ? withDashboardDemo(rawSummary) : { summary: rawSummary, isDemo: false }),
    [rawSummary, status],
  )

  const openEditor = () => navigate('/editor')
  const openKnowledge = () => navigate('/app/knowledge')
  const openTasks = () => navigate('/app/tasks')
  const openApprovals = () => navigate('/app/approvals')

  return <section className="dashboard-page page-enter">
    <header className="dashboard-heading">
      <div>
        <span className="dashboard-kicker">DOCUMENT OPERATIONS</span>
        <h1>文档工作台</h1>
        <p>
          {currentSpace
            ? `${currentSpace.name} · 招标解析、知识检索、对话编辑与成果下载`
            : '当前没有可用空间'}
        </p>
      </div>
      <div className="dashboard-heading-side">
        <div className="dashboard-status"><i /> 系统链路正常</div>
      </div>
    </header>
    {status === 'loading' ? <div data-testid="dashboard-loading" className="dashboard-syncing">正在同步空间数据…</div> : null}
    {status === 'error' ? <div className="dashboard-syncing is-error">工作台数据加载失败，页面已进入保护状态</div> : null}
    <QuickStartBar
      onOpenKnowledge={openKnowledge}
      onOpenEditor={openEditor}
      onOpenTasks={openTasks}
      onOpenApprovals={openApprovals}
    />
    <DashboardStatusStrip summary={summary} status={status} />
    <div className="dashboard-workspace">
      <RecentDocumentsSection items={summary.recent_documents} status={status} onOpenEditor={openEditor} />
      <ActionRail summary={summary} status={status} onOpenTasks={openTasks} onOpenApprovals={openApprovals} />
    </div>
  </section>
}
