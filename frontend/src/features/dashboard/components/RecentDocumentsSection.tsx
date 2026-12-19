import { FileWordOutlined } from '@ant-design/icons'
import { Alert, Empty, Skeleton } from 'antd'
import { documentStateLabel, formatRelativeTime } from '../labels'
import type { DashboardStatus, RecentDocument } from '../types'

interface RecentDocumentsSectionProps {
  items: RecentDocument[]
  status: DashboardStatus
  onOpenEditor?: () => void
}

export function RecentDocumentsSection({ items, status, onOpenEditor }: RecentDocumentsSectionProps) {
  let content = <div className="dashboard-document-list">{items.map(item => {
    const state = item.state ?? 'recent'
    return <article className="dashboard-document-row" key={item.document_id}>
      <span className="dashboard-document-icon"><FileWordOutlined /></span>
      <div>
        <strong>{item.title}</strong>
        <small>
          V{item.version_number}
          {item.modified_by_display_name ? ` · ${item.modified_by_display_name}` : ''}
          {item.last_action ? ` · ${item.last_action}` : ''}
        </small>
      </div>
      <span className={`dashboard-document-state is-${state}`}>{documentStateLabel[state]}</span>
      <time dateTime={item.modified_at}>{formatRelativeTime(item.modified_at)}</time>
    </article>
  })}</div>

  if (status === 'loading') content = <Skeleton active paragraph={{ rows: 4 }} title={false} />
  if (status === 'error') content = <Alert type="error" showIcon title="加载失败" description="最近文档暂时无法读取" />
  if (status === 'success' && items.length === 0) {
    content = <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description="还没有文档使用痕迹。上传 Word，用一句话开始边聊边改。"
    >
      {onOpenEditor ? <button type="button" className="dashboard-empty-action" onClick={onOpenEditor}>去创作</button> : null}
    </Empty>
  }

  return <section data-testid="dashboard-recent-documents" className="dashboard-open-section">
    <header>
      <h2>最近创作</h2>
      <button type="button" onClick={onOpenEditor}>打开编辑器</button>
    </header>
    {content}
  </section>
}
