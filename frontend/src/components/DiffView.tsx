import { useEffect, useState } from 'react'
import { Alert, Button, Empty, Spin } from 'antd'
import { DiffOutlined, EyeInvisibleOutlined, EyeOutlined } from '@ant-design/icons'
import { api } from '../api/legacy-client'
import type { DiffItem, DiffStats } from '../types'
import './ai/ai.css'

export default function DiffView(props: {
  sid: string
  fileId: string
  oldVersion: number
  newVersion: number
}) {
  const { sid, fileId, oldVersion, newVersion } = props
  const [items, setItems] = useState<DiffItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [stats, setStats] = useState<DiffStats>({ added: 0, removed: 0, changed: 0 })
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    ;(async () => {
      try {
        if (cancelled) return
        const data = await api.diffVersions(sid, fileId, oldVersion, newVersion)
        setItems(data.items)
        setStats(data.stats)
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : '获取 diff 失败')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [sid, fileId, oldVersion, newVersion])

  if (loading) return <Spin style={{ padding: 40, display: 'block' }} />
  if (error) return <Alert type="error" title={error} style={{ margin: 16 }} />
  if (!items.length) return <Empty description="两个版本内容相同" style={{ marginTop: 60 }} />

  const changedItems = items.filter(i => i.kind !== 'unchanged')
  const hiddenCount = items.length - changedItems.length
  const visibleItems = showAll ? items : changedItems

  return (
    <section className="ai-diff">
      <header className="ai-diff-head">
        <DiffOutlined />
        <div><b>版本变更</b><small>v{oldVersion} → v{newVersion}</small></div>
        <div className="ai-diff-stats">
          <span className="is-added">+{stats.added}</span>
          <span className="is-removed">-{stats.removed}</span>
          <span className="is-changed">~{stats.changed}</span>
        </div>
        {hiddenCount > 0 ? <Button
          type="text"
          size="small"
          icon={showAll ? <EyeInvisibleOutlined /> : <EyeOutlined />}
          onClick={() => setShowAll(value => !value)}
        >
          {showAll ? '只看变更' : `显示全部 ${items.length}`}
        </Button> : null}
      </header>

      {changedItems.length === 0 && items.length > 0 && (
        <Alert type="info" title="两个版本文本内容相同（可能仅有格式/表格结构变化）" />
      )}

      {visibleItems.length > 0 && (
      <div className="ai-diff-list">
        {visibleItems.map((item, i) => {
          if (item.kind === 'unchanged') {
            return (
              <article key={i} className="ai-diff-item is-unchanged">
                <header><span>未变更</span><code>{item.block_id}</code></header>
                <p>
                  {(item.text || '').slice(0, 120)}{(item.text || '').length > 120 ? '…' : ''}
                </p>
              </article>
            )
          }
          if (item.kind === 'added') {
            return (
              <article key={i} className="ai-diff-item is-added">
                <header><span>新增</span><code>{item.block_id} {item.block_kind === 'tbl' ? '表格' : ''}</code></header>
                <p>+ {item.text || '(表格)'}</p>
              </article>
            )
          }
          if (item.kind === 'removed') {
            return (
              <article key={i} className="ai-diff-item is-removed">
                <header><span>删除</span><code>{item.block_id} {item.block_kind === 'tbl' ? '表格' : ''}</code></header>
                <p>- {item.text || '(表格)'}</p>
              </article>
            )
          }
          return (
            <article key={i} className="ai-diff-item is-changed">
              <header><span>修改</span><code>{item.old_block_id && item.old_block_id !== item.block_id
                ? `${item.old_block_id} → ${item.block_id}` : item.block_id}</code></header>
              <p className="is-before">- {item.old_text}</p>
              <p className="is-after">+ {item.new_text}</p>
            </article>
          )
        })}
      </div>
      )}
    </section>
  )
}
