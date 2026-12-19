import { useEffect, useMemo, useState } from 'react'
import { useSpace } from '../spaces/SpaceProvider'
import { OperationsDetailPanel } from './components/OperationsDetailPanel'
import { OperationsFilters } from './components/OperationsFilters'
import { OperationsPageHeader } from './components/OperationsPageHeader'
import { OperationsTable } from './components/OperationsTable'
import { filterDemoApprovals } from './demoData'
import { useApprovals } from './hooks/useApprovals'
import type { ApprovalOperation, ApprovalOperationStatus, OperationColumn, OperationFilter } from './types'

type ApprovalFilter = 'all' | ApprovalOperationStatus
const statusLabel: Record<ApprovalOperationStatus, string> = {
  pending: '待审批', approved: '已通过', rejected: '已驳回',
}
const formatTime = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const columns: OperationColumn<ApprovalOperation>[] = [
  { key: 'title', label: '文档', className: 'operation-title', render: item => <strong>{item.document_title}</strong> },
  { key: 'submitter', label: '提交人', render: item => item.submitted_by_display_name },
  { key: 'submittedAt', label: '提交时间', render: item => formatTime(item.submitted_at) },
  { key: 'version', label: '版本', render: item => `V${item.version_number}` },
  { key: 'status', label: '状态', render: item => <b className={`operation-status is-${item.status}`}>{statusLabel[item.status]}</b> },
]

export default function ApprovalsPage() {
  const { currentSpace } = useSpace()
  const [filter, setFilter] = useState<ApprovalFilter>('all')
  const status = filter === 'all' ? undefined : filter
  const { items: remoteItems, loading, error, reload, decide } = useApprovals(currentSpace?.id, status)
  const items = useMemo(
    () => (remoteItems.length > 0 ? remoteItems : filterDemoApprovals(null, status)),
    [remoteItems, status],
  )
  const [selectedId, setSelectedId] = useState('')
  const [rejecting, setRejecting] = useState(false)
  const [comment, setComment] = useState('')
  const selected = items.find(item => item.id === selectedId) ?? items[0]
  useEffect(() => {
    if (items.length && !items.some(item => item.id === selectedId)) setSelectedId(items[0].id)
  }, [items, selectedId])
  const filters = useMemo<OperationFilter<ApprovalFilter>[]>(() => [
    { key: 'all', label: '全部', count: filter === 'all' ? items.length : undefined },
    ...(['pending', 'approved', 'rejected'] as const).map(statusKey => ({
      key: statusKey,
      label: statusLabel[statusKey],
      count: filter === 'all'
        ? items.filter(item => item.status === statusKey).length
        : filter === statusKey ? items.length : undefined,
    })),
  ], [filter, items])
  const act = async (action: 'approve' | 'reject') => {
    if (!selected) return
    if (action === 'reject' && !comment.trim()) { setRejecting(true); return }
    await decide(selected.id, action, action === 'approve' ? '同意发布' : comment.trim())
    setRejecting(false)
    setComment('')
  }
  return <section className="operations-page page-enter">
    <OperationsPageHeader
      eyebrow="QUALITY GATE"
      title="审批中心"
      description="确认版本变更后再落盘，保证边聊边改可追溯。"
      meta={`${items.length} 项记录${currentSpace ? ` · ${currentSpace.name}` : ''}`}
    />
    {error ? <p role="alert">{error} <button type="button" onClick={() => void reload()}>重试</button></p> : null}
    <div className="operations-layout"><main>
      <OperationsFilters filters={filters} active={filter} onChange={setFilter} />
      {loading && remoteItems.length === 0 ? <p>正在加载审批…</p> : items.length ? (
        <OperationsTable
          items={items}
          columns={columns}
          selectedId={selected?.id ?? ''}
          getId={item => item.id}
          onSelect={item => setSelectedId(item.id)}
        />
      ) : <p>暂无审批记录</p>}
    </main>{selected ? <OperationsDetailPanel
      code={selected.id.toUpperCase()}
      title={selected.document_title}
      subtitle={selected.comment ?? '等待审批人处理'}
      fields={[
        { label: '版本', value: `V${selected.version_number}` },
        { label: '提交人', value: selected.submitted_by_display_name },
        { label: '提交时间', value: formatTime(selected.submitted_at) },
        { label: '状态', value: statusLabel[selected.status] },
      ]}
      actions={selected.status === 'pending' ? <div>
        {rejecting ? <textarea aria-label="驳回意见" value={comment} onChange={event => setComment(event.target.value)} /> : null}
        <button type="button" onClick={() => void act('approve')}>通过审批</button>
        <button type="button" onClick={() => void act('reject')}>驳回</button>
      </div> : undefined}
    /> : null}</div>
  </section>
}
