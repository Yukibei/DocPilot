import { Alert, Descriptions, Empty, Spin, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { fetchChunk } from './api'
import { MethodologyPane } from './MethodologyPane'
import {
  CONTENT_ROLE_LABEL,
  REUSE_POLICY_LABEL,
  type ChunkDetail,
  type EvidenceView,
  type KnowledgeStats,
  type TagBucket,
} from './types'

interface Props {
  stats: KnowledgeStats | null
  tags: TagBucket[]
  selected: EvidenceView | null
  sectionPath: string[] | null
  sectionEvidence: EvidenceView[]
  sectionLoading: boolean
  sectionError: string | null
  onPick: (evidence: EvidenceView) => void
}

/** 每种复用策略对新项目投标意味着什么，直接决定证据能否落进新文档 */
const POLICY_HINT: Record<string, string> = {
  adaptable_method: '施工方法与工艺，可直接迁移复用',
  quote_required: '规范与技术要求，引用时须保留原文',
  same_project_only: '原项目专属事实，换项目必须人工替换',
  resource_commitment: '人员设备等资源承诺，新项目需重新确认',
  credential_evidence: '资质与业绩证明，新项目需替换为对应材料',
  structure_only: '仅提供结构骨架，不含可引用事实',
}

export function EvidencePane({
  stats, tags, selected, sectionPath, sectionEvidence, sectionLoading, sectionError, onPick,
}: Props) {
  const [detail, setDetail] = useState<ChunkDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!selected) { setDetail(null); return }
    let alive = true
    setBusy(true)
    setError(null)
    fetchChunk(selected.chunk_id)
      .then(value => { if (alive) setDetail(value) })
      .catch(cause => { if (alive) setError(cause instanceof Error ? cause.message : '读取原文失败') })
      .finally(() => { if (alive) setBusy(false) })
    return () => { alive = false }
  }, [selected])

  if (!selected) {
    if (sectionPath) {
      return <div className="knowledge-detail knowledge-section-evidence">
        <nav className="knowledge-breadcrumb">当前章节：{sectionPath.join(' > ')}</nav>
        {sectionError ? <Alert type="error" showIcon message={sectionError} /> : null}
        {sectionLoading ? <div className="knowledge-loading"><Spin /> <span>正在读取章节切片…</span></div> : null}
        {!sectionLoading && !sectionEvidence.length ? <Empty description="当前章节暂无可展示切片" /> : null}
        {sectionEvidence.map(evidence => <button
          key={evidence.chunk_id}
          type="button"
          className="knowledge-evidence-card"
          onClick={() => onPick(evidence)}
        >
          <div className="knowledge-evidence-card-head">
            <span>{evidence.locator}</span>
            <span>{evidence.chunk_id.slice(0, 10)}</span>
          </div>
          <div className="knowledge-detail-tags">
            <Tag color={evidence.reusable ? 'blue' : 'orange'}>
              {REUSE_POLICY_LABEL[evidence.reuse_policy] ?? evidence.reuse_policy}
            </Tag>
            <Tag>{CONTENT_ROLE_LABEL[evidence.content_role] ?? evidence.content_role}</Tag>
            {evidence.needs_manual_review ? <Tag color="red">需人工复核</Tag> : null}
          </div>
          <p>{evidence.text}</p>
        </button>)}
      </div>
    }
    return <div className="knowledge-detail">
      <MethodologyPane stats={stats} tags={tags} sectionPath={sectionPath} />
    </div>
  }

  return <div className="knowledge-detail">
    <nav className="knowledge-breadcrumb">{selected.section_path.join(' > ')}</nav>
    <div className="knowledge-detail-tags">
      <Tag color={selected.reusable ? 'blue' : 'orange'}>
        {REUSE_POLICY_LABEL[selected.reuse_policy] ?? selected.reuse_policy}
      </Tag>
      <Tag>{CONTENT_ROLE_LABEL[selected.content_role] ?? selected.content_role}</Tag>
      {selected.needs_manual_review
        ? <Tag color="red">换项目须人工确认</Tag>
        : null}
    </div>
    <p className="knowledge-policy-hint">{POLICY_HINT[selected.reuse_policy] ?? ''}</p>

    {error ? <Alert type="error" showIcon message={error} /> : null}
    {busy ? <div className="knowledge-loading"><Spin /> <span>正在读取原文…</span></div> : null}

    <article className="knowledge-origin">{detail ? detail.normalized_text : selected.text}</article>

    <Descriptions size="small" column={1} bordered title="溯源信息">
      <Descriptions.Item label="切片编号">{selected.chunk_id}</Descriptions.Item>
      <Descriptions.Item label="原文定位">{selected.locator}</Descriptions.Item>
      <Descriptions.Item label="相关度">{selected.score.toFixed(4)}</Descriptions.Item>
      <Descriptions.Item label="要求性质">{selected.requirement_kind}</Descriptions.Item>
    </Descriptions>
  </div>
}
