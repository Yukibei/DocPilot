import { ArrowRightOutlined, FileSearchOutlined, SearchOutlined } from '@ant-design/icons'
import { Alert, Button, Empty, Input, InputNumber, Select, Spin, Tag } from 'antd'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchChunk, fetchSources, searchEvidence } from '../knowledge/api'
import { CONTENT_ROLE_LABEL, REUSE_POLICY_LABEL, type EvidenceView, type KnowledgeSourceView } from '../knowledge/types'
import { ModuleProcess, type ModuleProcessStep } from '../workflow/ModuleProcess'
import './retrieval.css'

const reuseOptions = Object.entries(REUSE_POLICY_LABEL).map(([value, label]) => ({ value, label }))
const contentRoleOptions = Object.entries(CONTENT_ROLE_LABEL).map(([value, label]) => ({ value, label }))

function processSteps(resultCount: number, selected: EvidenceView | null, detailLoaded: boolean): ModuleProcessStep[] {
  return [
    { key: 'query', label: '检索条件', detail: '关键词、文档源和复用策略', state: resultCount ? 'done' : 'active' },
    { key: 'recall', label: '召回证据', detail: resultCount ? `命中 ${resultCount} 条证据` : '等待执行检索', state: resultCount ? 'done' : 'pending' },
    { key: 'verify', label: '核验原文', detail: selected ? '查看章节和原文定位' : '选择一条证据', state: detailLoaded ? 'done' : selected ? 'active' : 'pending' },
    { key: 'reuse', label: '进入编制', detail: '带证据进入投标工作区', state: detailLoaded ? 'active' : 'pending' },
  ]
}

export default function RetrievalPage() {
  const [sources, setSources] = useState<KnowledgeSourceView[]>([])
  const [sourceSha256s, setSourceSha256s] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [topK, setTopK] = useState(8)
  const [reusePolicies, setReusePolicies] = useState<string[]>([])
  const [contentRoles, setContentRoles] = useState<string[]>([])
  const [results, setResults] = useState<EvidenceView[]>([])
  const [selected, setSelected] = useState<EvidenceView | null>(null)
  const [detail, setDetail] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetchSources().then(setSources).catch(cause => setError(cause instanceof Error ? cause.message : '知识源加载失败'))
  }, [])

  useEffect(() => {
    if (!selected) { setDetail(null); return }
    let alive = true
    setDetailLoading(true)
    fetchChunk(selected.chunk_id)
      .then(chunk => { if (alive) setDetail(chunk.normalized_text) })
      .catch(cause => { if (alive) setError(cause instanceof Error ? cause.message : '原文读取失败') })
      .finally(() => { if (alive) setDetailLoading(false) })
    return () => { alive = false }
  }, [selected])

  const runSearch = async () => {
    const value = question.trim()
    if (!value || loading) return
    setLoading(true)
    setError(null)
    setSelected(null)
    try {
      const response = await searchEvidence(value, topK, reusePolicies, sourceSha256s, contentRoles)
      setResults(response.evidences)
    } catch (cause) {
      setResults([])
      setError(cause instanceof Error ? cause.message : '检索失败')
    } finally { setLoading(false) }
  }

  const sourceOptions = useMemo(() => sources.map(source => ({ value: source.source_sha256, label: `${source.source_filename}（${source.indexed_count} 条）` })), [sources])
  const steps = processSteps(results.length, selected, Boolean(detail))

  return <main className="retrieval-page page-enter">
    <header className="retrieval-header">
      <div><span className="module-kicker">EVIDENCE RETRIEVAL / 证据检索</span><h1>智能检索模块</h1><p>先限定知识源和复用策略，再查看带章节定位的原文证据。</p></div>
      <Link to="/app/tenders/workspace">进入招标解析 <ArrowRightOutlined /></Link>
    </header>
    <ModuleProcess steps={steps} />
    {error ? <Alert type="error" showIcon message={error} closable onClose={() => setError(null)} /> : null}
    <section className="retrieval-query-panel">
      <div className="retrieval-query-main">
        <label htmlFor="retrieval-question">检索问题</label>
        <Input.TextArea
          id="retrieval-question"
          value={question}
          size="large"
          autoSize={{ minRows: 3, maxRows: 5 }}
          placeholder="例如：钢结构防腐涂装的设计年限和验收要求是什么？"
          onChange={event => setQuestion(event.target.value)}
          onPressEnter={event => { if (!event.shiftKey) { event.preventDefault(); void runSearch() } }}
        />
      </div>
      <div className="retrieval-query-filters">
        <div className="retrieval-filter-field">
          <label>知识源</label>
          <Select size="large" mode="multiple" allowClear placeholder="全部知识源" value={sourceSha256s} options={sourceOptions} onChange={setSourceSha256s} />
        </div>
        <div className="retrieval-filter-field">
          <label>复用策略</label>
          <Select size="large" mode="multiple" allowClear placeholder="全部策略" value={reusePolicies} options={reuseOptions} onChange={setReusePolicies} />
        </div>
        <div className="retrieval-filter-field">
          <label>内容类型</label>
          <Select size="large" mode="multiple" allowClear placeholder="全部内容类型" value={contentRoles} options={contentRoleOptions} onChange={setContentRoles} />
        </div>
        <div className="retrieval-filter-field">
          <label>召回数量</label>
          <InputNumber size="large" min={3} max={20} value={topK} onChange={value => setTopK(value ?? 8)} />
        </div>
        <Button className="retrieval-search-action" size="large" type="primary" icon={<SearchOutlined />} disabled={!question.trim() || loading} onClick={() => void runSearch()}>
          {loading ? '检索中…' : '执行检索'}
        </Button>
      </div>
    </section>
    <div className="retrieval-results-layout">
      <section className="retrieval-results-panel">
        <header><div><span>召回结果</span><h2>{results.length ? `命中 ${results.length} 条证据` : '等待检索'}</h2></div><small>点击结果查看完整原文</small></header>
        {loading ? <div className="retrieval-empty"><Spin /><span>正在从知识库召回证据…</span></div> : null}
        {!loading && !results.length ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="输入问题后执行检索" /> : null}
        <div className="retrieval-result-list">
          {results.map((item, index) => <button type="button" key={item.chunk_id} className={`retrieval-result${selected?.chunk_id === item.chunk_id ? ' is-selected' : ''}`} onClick={() => setSelected(item)}>
            <header><b>E{String(index + 1).padStart(2, '0')}</b><span>相关度 {item.score.toFixed(3)}</span></header>
            <p className="retrieval-result-path">{item.section_path.join(' > ') || '未标注章节'} · {item.locator}</p>
            <p>{item.text}</p>
            <footer><Tag color={item.reusable ? 'blue' : 'orange'}>{REUSE_POLICY_LABEL[item.reuse_policy] ?? item.reuse_policy}</Tag><Tag>{CONTENT_ROLE_LABEL[item.content_role] ?? item.content_role}</Tag>{item.needs_manual_review ? <Tag color="red">需人工复核</Tag> : null}</footer>
          </button>)}
        </div>
      </section>
      <aside className="retrieval-detail-panel">
        <header><FileSearchOutlined /><div><span>原文核验</span><h2>{selected ? selected.locator : '选择一条证据'}</h2></div></header>
        {selected ? <>
          <div className="retrieval-detail-meta"><span>{selected.section_path.join(' > ') || '未标注章节'}</span><span>相关度 {selected.score.toFixed(4)}</span></div>
          {detailLoading ? <div className="retrieval-empty"><Spin /><span>正在读取原文…</span></div> : <article className="retrieval-origin">{detail ?? selected.text}</article>}
          <div className="retrieval-detail-actions"><Link to="/app/generate">带证据进入投标编制 <ArrowRightOutlined /></Link></div>
        </> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="从左侧选择证据" />}
      </aside>
    </div>
  </main>
}
