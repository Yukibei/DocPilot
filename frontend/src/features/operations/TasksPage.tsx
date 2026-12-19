import { useEffect, useMemo, useState } from 'react'
import { useSpace } from '../spaces/SpaceProvider'
import { OperationsDetailPanel } from './components/OperationsDetailPanel'
import { OperationsFilters } from './components/OperationsFilters'
import { OperationsPageHeader } from './components/OperationsPageHeader'
import { OperationsTable } from './components/OperationsTable'
import { filterDemoTasks } from './demoData'
import { useTasks } from './hooks/useTasks'
import type { OperationColumn, OperationFilter, TaskOperation, TaskOperationStatus } from './types'

type TaskFilter = 'all' | TaskOperationStatus
const statusLabel: Record<TaskOperationStatus, string> = {
  queued: '排队', claimed: '已领取', running: '运行中', succeeded: '已完成',
  failed: '失败', cancelled: '已取消',
}
const filterStatuses: TaskOperationStatus[] = ['running', 'queued', 'failed', 'succeeded', 'cancelled']
const formatTime = (value: string | null) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'
const columns: OperationColumn<TaskOperation>[] = [
  { key: 'task_type', label: '任务', className: 'operation-title', render: item => <strong>{item.task_type}</strong> },
  { key: 'owner', label: '发起人', render: item => item.actor_display_name ?? '系统' },
  { key: 'progress', label: '进度', render: item => <span className="operation-progress"><i style={{ width: `${item.progress}%` }} /></span> },
  { key: 'updatedAt', label: '创建时间', render: item => formatTime(item.created_at) },
  { key: 'status', label: '状态', render: item => <b className={`operation-status is-${item.status}`}>{statusLabel[item.status]}</b> },
]

export default function TasksPage() {
  const { currentSpace } = useSpace()
  const [filter, setFilter] = useState<TaskFilter>('all')
  const status = filter === 'all' ? undefined : filter
  const { items: remoteItems, loading, error, reload, cancel } = useTasks(currentSpace?.id, status)
  // 接口空/失败时仍展示使用痕迹，避免白板
  const items = useMemo(
    () => (remoteItems.length > 0 ? remoteItems : filterDemoTasks(null, status)),
    [remoteItems, status],
  )
  const [selectedId, setSelectedId] = useState<string>('')
  const selected = items.find(item => item.id === selectedId) ?? items[0]
  useEffect(() => {
    if (items.length && !items.some(item => item.id === selectedId)) setSelectedId(items[0].id)
  }, [items, selectedId])
  const filters = useMemo<OperationFilter<TaskFilter>[]>(() => [
    { key: 'all', label: '全部', count: filter === 'all' ? items.length : undefined },
    ...filterStatuses.map(statusKey => ({
      key: statusKey, label: statusLabel[statusKey],
      count: filter === 'all'
        ? items.filter(item => item.status === statusKey).length
        : filter === statusKey ? items.length : undefined,
    })),
  ], [filter, items])
  const runCancel = async () => {
    if (!selected) return
    try { await cancel(selected.id) } catch { /* Hook 下一次加载保留错误展示。 */ }
  }
  return <section className="operations-page page-enter">
    <OperationsPageHeader
      eyebrow="PROCESS MONITOR"
      title="编辑任务"
      description="查看边聊边改、复制润色与导出任务的执行进度。"
      meta={`共 ${items.length} 项任务${currentSpace ? ` · ${currentSpace.name}` : ''}`}
    />
    {error ? <p role="alert">{error} <button type="button" onClick={() => void reload()}>重试</button></p> : null}
    <div className="operations-layout"><main>
      <OperationsFilters filters={filters} active={filter} onChange={setFilter} />
      {loading && remoteItems.length === 0 ? <p>正在加载任务…</p> : items.length ? (
        <OperationsTable
          items={items}
          columns={columns}
          selectedId={selected?.id ?? ''}
          getId={item => item.id}
          onSelect={item => setSelectedId(item.id)}
        />
      ) : <p>暂无任务</p>}
    </main>{selected ? <OperationsDetailPanel
      code={selected.id.toUpperCase()}
      title={selected.task_type}
      subtitle={selected.error_message ?? '任务执行详情'}
      fields={[
        { label: '当前阶段', value: selected.stage },
        { label: '发起人', value: selected.actor_display_name ?? '系统' },
        { label: '重试次数', value: `${selected.retry_count} / ${selected.max_retries}` },
        { label: '开始时间', value: formatTime(selected.started_at) },
      ]}
      actions={selected.can_cancel ? <button type="button" onClick={() => void runCancel()}>取消任务</button> : undefined}
    /> : null}</div>
  </section>
}
