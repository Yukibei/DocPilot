import {
  ArrowRightOutlined,
  BookOutlined,
  FileProtectOutlined,
  GatewayOutlined,
  InboxOutlined,
  PictureOutlined,
  ToolOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchSources } from '../knowledge/api'
import { IntakeModal } from '../knowledge/intake/IntakeModal'
import { ModuleProcess } from '../workflow/ModuleProcess'
import {
  DOCUMENT_TYPE_OPTIONS,
  type DocumentIntakeType,
} from '../knowledge/intake/documentTypes'
import type { KnowledgeSourceView } from '../knowledge/types'
import './document-management.css'

function typeIcon(type: DocumentIntakeType) {
  if (type === 'standard') return <BookOutlined />
  if (type === 'historical_technical_bid') return <FileProtectOutlined />
  if (type === 'construction_method') return <ToolOutlined />
  if (type === 'hazardous_project') return <WarningOutlined />
  if (type === 'cad_drawing') return <GatewayOutlined />
  return <PictureOutlined />
}

export default function DocumentManagementPage() {
  const [intakeOpen, setIntakeOpen] = useState(false)
  const [selectedType, setSelectedType] = useState<DocumentIntakeType | null>(null)
  const [sources, setSources] = useState<KnowledgeSourceView[]>([])
  const [sourcesLoading, setSourcesLoading] = useState(true)

  const loadSources = useCallback(async () => {
    setSourcesLoading(true)
    try { setSources(await fetchSources()) }
    catch { setSources([]) }
    finally { setSourcesLoading(false) }
  }, [])

  useEffect(() => { void loadSources() }, [loadSources])

  const openIntake = (type: DocumentIntakeType | null) => {
    setSelectedType(type)
    setIntakeOpen(true)
  }

  return <main className="document-management-page page-enter">
    <header className="document-management-hero">
      <div>
        <span className="module-kicker">DOCUMENT OPERATIONS / 文档管理</span>
        <h1>文档管理模块</h1>
        <p>先确定资料类型，再进入对应的清洗、解析、实体抽取和归档管线。</p>
      </div>
      <button type="button" className="document-primary-action" onClick={() => openIntake(null)}>
        <InboxOutlined /> 导入资料
      </button>
    </header>

    <ModuleProcess steps={[
      { key: 'select', label: '选择类型', detail: '明确资料用途与处理边界', state: 'active' },
      { key: 'parse', label: '结构解析', detail: '清洗、章节、实体和媒体识别', state: 'pending' },
      { key: 'archive', label: '归档入库', detail: sources.length ? `${sources.length} 个知识源已入库` : '等待首份资料入库', state: sources.length ? 'done' : 'pending' },
    ]} />

    <section className="document-type-section">
      <header><div><span>资料入口</span><h2>六类文档，一套受控流程</h2></div><small>蓝色状态表示当前可真实导入</small></header>
      <div className="document-type-cards">
        {DOCUMENT_TYPE_OPTIONS.map((option, index) => <button
          key={option.key}
          type="button"
          className={`document-type-card${option.available ? '' : ' is-pending'}`}
          onClick={() => openIntake(option.key)}
        >
          <span className="document-card-index">0{index + 1}</span>
          <span className="document-card-icon">{typeIcon(option.key)}</span>
          <span className="document-card-copy">
            <b>{option.label}</b>
            <small>{option.description}</small>
            <em>{option.pipeline}</em>
          </span>
          <span className="document-card-state">{option.available ? '可导入' : '待接入'}</span>
        </button>)}
      </div>
    </section>

    <section className="document-source-panel">
      <header><div><span>已入库资料</span><h2>知识源与索引状态</h2></div><small>{sourcesLoading ? '正在读取…' : `共 ${sources.length} 个知识源`}</small></header>
      {sources.length ? <div className="document-source-list">{sources.slice(0, 6).map(source => <article key={source.source_sha256}><div><b>{source.source_filename}</b><small>{source.source_sha256.slice(0, 12)}…</small></div><strong>{source.indexed_count}<small> 个切片</small></strong><Link to="/app/knowledge">查看知识库 <ArrowRightOutlined /></Link></article>)}</div> : <p className="document-source-empty">完成一次导入后，这里会显示清洗后的知识源、切片数量和可追溯入口。</p>}
    </section>

    <section className="document-existing-tools">
      <div><span>保留能力</span><h2>已有模块继续使用</h2><p>没有融合进六条主线的能力不会删除，仍可独立进入。</p></div>
      <Link to="/editor">文档编辑器 <ArrowRightOutlined /></Link>
      <Link to="/app/tasks">编辑任务 <ArrowRightOutlined /></Link>
      <Link to="/app/approvals">审批中心 <ArrowRightOutlined /></Link>
    </section>

    <IntakeModal
      open={intakeOpen}
      initialType={selectedType}
      onClose={() => setIntakeOpen(false)}
      onCompleted={() => { void loadSources() }}
    />
  </main>
}
