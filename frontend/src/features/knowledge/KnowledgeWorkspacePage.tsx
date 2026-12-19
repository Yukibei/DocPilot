import { CloudUploadOutlined } from '@ant-design/icons'
import { Alert, Button, Select } from 'antd'
import { useCallback, useEffect, useState } from 'react'
import { fetchSectionChunks, fetchSections, fetchSources, fetchStats, fetchTags } from './api'
import { AssistantPane } from './AssistantPane'
import { EvidencePane } from './EvidencePane'
import { IntakeModal } from './intake/IntakeModal'
import { SectionTreePane } from './SectionTreePane'
import { ModuleProcess } from '../workflow/ModuleProcess'
import type {
  EvidenceView,
  KnowledgeSourceView,
  KnowledgeStats,
  SectionNode,
  TagBucket,
} from './types'
import './knowledge.css'

const LEFT_DEFAULT = 280
const RIGHT_DEFAULT = 360
const LEFT_RANGE = [200, 480] as const
const RIGHT_RANGE = [300, 560] as const

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

export default function KnowledgeWorkspacePage() {
  const [stats, setStats] = useState<KnowledgeStats | null>(null)
  const [sections, setSections] = useState<SectionNode[]>([])
  const [tags, setTags] = useState<TagBucket[]>([])
  const [knowledgeSources, setKnowledgeSources] = useState<KnowledgeSourceView[]>([])
  const [activeSourceSha256, setActiveSourceSha256] = useState('')
  const [selected, setSelected] = useState<EvidenceView | null>(null)
  const [sectionPath, setSectionPath] = useState<string[] | null>(null)
  const [sectionEvidence, setSectionEvidence] = useState<EvidenceView[]>([])
  const [sectionLoading, setSectionLoading] = useState(false)
  const [sectionError, setSectionError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [intakeOpen, setIntakeOpen] = useState(false)
  const [sourcesLoading, setSourcesLoading] = useState(true)
  const [leftWidth, setLeftWidth] = useState(LEFT_DEFAULT)
  const [rightWidth, setRightWidth] = useState(RIGHT_DEFAULT)

  const loadSources = useCallback(async () => {
    setSourcesLoading(true)
    try {
      const sourceValue = await fetchSources()
      setKnowledgeSources(sourceValue)
      // 默认展示证据量最大的主知识库，避免刚入库的小文档抢占默认视图
      const primary = sourceValue.reduce<KnowledgeSourceView | undefined>(
        (largest, item) => (largest && largest.indexed_count >= item.indexed_count ? largest : item),
        undefined,
      )
      setActiveSourceSha256(current => current || primary?.source_sha256 || '')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '知识库加载失败')
    } finally { setSourcesLoading(false) }
  }, [])

  const loadKnowledge = useCallback(async () => {
    if (!activeSourceSha256) return
    try {
      const [statsValue, sectionValue, tagValue] = await Promise.all([
        fetchStats(activeSourceSha256), fetchSections(activeSourceSha256), fetchTags(activeSourceSha256),
      ])
      setStats(statsValue)
      setSections(sectionValue)
      setTags(tagValue)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '知识库加载失败')
    }
  }, [activeSourceSha256])

  useEffect(() => { void loadSources() }, [loadSources])
  useEffect(() => { void loadKnowledge() }, [loadKnowledge])

  const selectSection = useCallback((path: string[] | null) => {
    setSectionPath(path)
    setSelected(null)
    setSectionEvidence([])
    setSectionError(null)
    if (!path) return
    setSectionLoading(true)
    void fetchSectionChunks(path, activeSourceSha256)
      .then(setSectionEvidence)
      .catch(cause => setSectionError(cause instanceof Error ? cause.message : '章节切片加载失败'))
      .finally(() => setSectionLoading(false))
  }, [activeSourceSha256])

  const switchSource = useCallback((sourceSha256: string) => {
    setActiveSourceSha256(sourceSha256)
    setSelected(null)
    setSectionPath(null)
    setSectionEvidence([])
    setSectionError(null)
  }, [])

  const handleIntakeCompleted = useCallback(() => { void loadSources() }, [loadSources])
  const processSteps = [
    { key: 'source', label: '资料源', detail: stats ? `${knowledgeSources.length} 个知识源已载入` : '等待选择知识源', state: stats ? 'done' as const : 'active' as const },
    { key: 'chapter', label: '章节结构', detail: sectionPath ? sectionPath.join(' > ') : '从左侧章节树选择', state: sectionPath ? 'done' as const : stats ? 'active' as const : 'pending' as const },
    { key: 'evidence', label: '证据原文', detail: selected ? '已打开原文定位' : '点击检索结果查看', state: selected ? 'done' as const : sectionPath ? 'active' as const : 'pending' as const },
    { key: 'reuse', label: '复用决策', detail: selected?.reusable ? '可带证据进入编制' : '需人工复核后使用', state: selected ? 'active' as const : 'pending' as const },
  ]

  const startDrag = useCallback((side: 'left' | 'right') => (event: React.MouseEvent) => {
    event.preventDefault()
    const originX = event.clientX
    const originLeft = leftWidth
    const originRight = rightWidth
    const onMove = (moveEvent: MouseEvent) => {
      const delta = moveEvent.clientX - originX
      if (side === 'left') setLeftWidth(clamp(originLeft + delta, ...LEFT_RANGE))
      else setRightWidth(clamp(originRight - delta, ...RIGHT_RANGE))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
      document.body.classList.remove('is-resizing')
    }
    document.body.classList.add('is-resizing')
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [leftWidth, rightWidth])

  return <div className="knowledge-workspace">
    <header className="knowledge-header">
      <div>
        <span>KNOWLEDGE BASE / 资料沉淀</span>
        <h1>知识库模块</h1>
        <Select
          className="knowledge-source-switcher"
          value={activeSourceSha256 || undefined}
          loading={sourcesLoading}
          disabled={!sourcesLoading && !knowledgeSources.length}
          placeholder={sourcesLoading ? '正在加载知识源' : '暂无知识源，请先添加文档'}
          onChange={switchSource}
          options={knowledgeSources.map(source => ({
            value: source.source_sha256,
            label: (
              <span className="knowledge-source-option" title={source.source_filename}>
                <span className="knowledge-source-option-name">{source.source_filename}</span>
                <span className="knowledge-source-option-count">（{source.indexed_count} 个切片）</span>
              </span>
            ),
          }))}
        />
      </div>
      <div className="knowledge-metrics">
        <b>{stats?.indexed_count ?? 0}</b><span>已索引切片</span>
        <b>{knowledgeSources.length}</b><span>知识源</span>
        <b>{sections.length}</b><span>章节路径</span>
        <Button icon={<CloudUploadOutlined />} onClick={() => setIntakeOpen(true)}>
          添加文档
        </Button>
      </div>
    </header>

    <ModuleProcess steps={processSteps} />

    <IntakeModal
      open={intakeOpen}
      onClose={() => setIntakeOpen(false)}
      onCompleted={handleIntakeCompleted}
    />

    {error ? <Alert type="error" showIcon message={error} banner /> : null}

    <div className="knowledge-body">
      <aside style={{ width: leftWidth }}>
        <SectionTreePane sections={sections} onSelect={selectSection} />
      </aside>
      <div className="knowledge-resizer" onMouseDown={startDrag('left')} role="separator" />
      <main><EvidencePane
        stats={stats}
        tags={tags}
        selected={selected}
        sectionPath={sectionPath}
        sectionEvidence={sectionEvidence}
        sectionLoading={sectionLoading}
        sectionError={sectionError}
        onPick={setSelected}
      /></main>
      <div className="knowledge-resizer" onMouseDown={startDrag('right')} role="separator" />
      <aside style={{ width: rightWidth }}>
        <div className="knowledge-pane-head">
          <b>知识检索</b>
          <span>检索结果均可展开查看原文、章节位置与复用标签</span>
        </div>
        {activeSourceSha256 ? <AssistantPane sourceSha256={activeSourceSha256} onPick={setSelected} /> : null}
      </aside>
    </div>
  </div>
}
