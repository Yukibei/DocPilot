import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Alert, Collapse, Skeleton, Tag, Tree, Typography } from 'antd'
import { OrderedListOutlined, TableOutlined } from '@ant-design/icons'
import type { DataNode } from 'antd/es/tree'

interface OutlineNode {
  id: string
  title: string
  level: number
  children?: OutlineNode[]
}

interface BlockInfo {
  id: string
  kind: 'p' | 'tbl'
  style?: string
  level?: number | null
  text?: string
  rows?: number
  cols?: number
}

function CollapseLabel(props: { icon: ReactNode; title: string; extra?: ReactNode }) {
  const { icon, title, extra } = props

  return (
    <span
      style={{
        minWidth: 0,
        display: 'flex',
        alignItems: 'center',
        gap: 6,
        overflow: 'hidden',
      }}
    >
      <span style={{ flex: '0 0 auto', color: '#1677ff', lineHeight: 1 }}>{icon}</span>
      <Typography.Text
        strong
        ellipsis={{ tooltip: title }}
        style={{ minWidth: 0, flex: 1, fontSize: 12 }}
      >
        {title}
      </Typography.Text>
      {extra && <span style={{ flex: '0 0 auto' }}>{extra}</span>}
    </span>
  )
}

export default function DocOutline(props: {
  sid: string
  fileId: string | null
  version?: number
  onBlockClick?: (blockId: string) => void
}) {
  const { sid, fileId, version, onBlockClick } = props
  const [outline, setOutline] = useState<OutlineNode[]>([])
  const [tables, setTables] = useState<BlockInfo[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!fileId) { setOutline([]); setTables([]); setLoadError(null); return }
    let cancelled = false
    setLoading(true)
    setLoadError(null)
    ;(async () => {
      try {
        const resp = await fetch(
          `/api/sessions/${sid}/files/${fileId}/structure${version ? `?version=${version}` : ''}`
        )
        const body = await resp.json()
        if (!resp.ok || body.code !== 0) {
          throw new Error(body.detail?.msg || body.msg || `HTTP ${resp.status}`)
        }
        if (cancelled) return
        setOutline(body.data.outline || [])
        setTables((body.data.blocks || []).filter((b: BlockInfo) => b.kind === 'tbl'))
      } catch (error) {
        if (!cancelled) {
          setOutline([])
          setTables([])
          setLoadError(error instanceof Error ? error.message : '文档结构解析失败')
        }
      }
      finally { if (!cancelled) setLoading(false) }
    })()
    return () => { cancelled = true }
  }, [sid, fileId, version])

  const toTreeData = (nodes: OutlineNode[]): DataNode[] =>
    nodes.map(n => ({
      key: n.id,
      title: (
        <Typography.Text
          style={{
            display: 'inline-block',
            maxWidth: 200,
            fontSize: 12,
            cursor: 'pointer',
            verticalAlign: 'middle',
          }}
          ellipsis={{ tooltip: n.title }}
          onClick={() => onBlockClick?.(n.id)}
        >
          {n.title}
        </Typography.Text>
      ),
      children: n.children?.length ? toTreeData(n.children) : undefined,
    }))

  if (!fileId) return null
  if (loading) return <Skeleton active paragraph={{ rows: 4 }} style={{ padding: 12 }} />

  return (
    <Collapse
      size="small"
      ghost
      defaultActiveKey={['outline']}
      style={{ minWidth: 0, overflow: 'hidden' }}
      items={[
        {
          key: 'outline',
          label: <CollapseLabel icon={<OrderedListOutlined />} title="文档大纲" />,
          children: loadError ? (
            <Alert type="error" showIcon title="文档大纲解析失败" description={loadError} />
          ) : outline.length ? (
            <Tree
              showLine
              defaultExpandAll
              blockNode
              treeData={toTreeData(outline)}
              style={{ minWidth: 0, overflow: 'hidden', fontSize: 12 }}
            />
          ) : (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              （未识别到标题样式）
            </Typography.Text>
          ),
        },
        {
          key: 'tables',
          label: (
            <CollapseLabel
              icon={<TableOutlined />}
              title="表格清单"
              extra={<Tag color="blue" style={{ marginInlineEnd: 0, fontSize: 10 }}>{tables.length}</Tag>}
            />
          ),
          children: tables.length ? (
            <div style={{ maxHeight: 200, overflowY: 'auto' }}>
              {tables.map(t => (
                <div
                  key={t.id}
                  onClick={() => onBlockClick?.(t.id)}
                  style={{
                    minWidth: 0,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '4px 8px',
                    cursor: 'pointer',
                    fontSize: 12,
                    borderBottom: '1px solid #f0f0f0',
                  }}
                >
                  <TableOutlined style={{ flex: '0 0 auto', color: '#1677ff' }} />
                  <Tag style={{ flex: '0 0 auto', marginInlineEnd: 0, fontSize: 10 }}>{t.id}</Tag>
                  <Typography.Text
                    ellipsis={{ tooltip: `${t.rows}行 × ${t.cols}列` }}
                    style={{ minWidth: 0, flex: 1, fontSize: 12 }}
                  >
                    {t.rows}行 × {t.cols}列
                  </Typography.Text>
                </div>
              ))}
            </div>
          ) : (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>无表格</Typography.Text>
          ),
        },
      ]}
    />
  )
}
