import { SearchOutlined, SendOutlined } from '@ant-design/icons'
import { Alert, Empty, Spin, Tag } from 'antd'
import { useState } from 'react'
import { searchEvidence, searchMedia } from './api'
import { REUSE_POLICY_LABEL, type EvidenceView, type MediaView } from './types'

interface Props {
  sourceSha256: string
  onPick(evidence: EvidenceView): void
}

interface Trace {
  question: string
  recalled: number
  reusable: number
  mediaRecalled: number
}

export function AssistantPane({ sourceSha256, onPick }: Props) {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [trace, setTrace] = useState<Trace | null>(null)
  const [evidences, setEvidences] = useState<EvidenceView[]>([])
  const [media, setMedia] = useState<MediaView[]>([])

  const run = async () => {
    const value = question.trim()
    if (!value || busy) return
    setBusy(true)
    setError(null)
    try {
      const [result, mediaResult] = await Promise.all([
        searchEvidence(value, 8, [], [sourceSha256]),
        searchMedia(value, 6, [sourceSha256]).catch(() => [] as MediaView[]),
      ])
      setEvidences(result.evidences)
      setMedia(mediaResult)
      setTrace({
        question: value,
        recalled: result.evidences.length,
        reusable: result.evidences.filter(item => item.reusable).length,
        mediaRecalled: mediaResult.length,
      })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '检索失败')
      setEvidences([])
      setMedia([])
      setTrace(null)
    } finally {
      setBusy(false)
    }
  }

  return <section className="knowledge-assistant">
    <div className="knowledge-composer">
      <textarea
        value={question}
        disabled={busy}
        placeholder="向知识库提问，例如：钢结构防腐涂装设计年限是多少"
        onChange={event => setQuestion(event.target.value)}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void run() }
        }}
      />
      <button type="button" disabled={!question.trim() || busy} onClick={() => void run()}>
        <SendOutlined />
      </button>
    </div>

    {error ? <Alert type="error" showIcon message={error} /> : null}

    {trace ? <div className="knowledge-trace">
      <p><SearchOutlined /> 正在检索知识库：<b>{trace.question}</b></p>
      <p>命中证据 <b>{trace.recalled}</b> 条，其中可直接复用 <b>{trace.reusable}</b> 条，图片 <b>{trace.mediaRecalled}</b> 张</p>
    </div> : null}

    <div className="knowledge-evidence-list">
      {busy ? <div className="knowledge-loading"><Spin /> <span>正在检索…</span></div> : null}
      {!busy && !evidences.length && !media.length
        ? <Empty description="尚未检索" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        : null}
      {evidences.map((item, index) => <article
        key={item.chunk_id}
        className="knowledge-evidence-card"
        onClick={() => onPick(item)}
      >
        <header>
          <b>E{index + 1}</b>
          <span className="knowledge-score">相关度 {item.score.toFixed(3)}</span>
        </header>
        <p className="knowledge-evidence-path">{item.section_path.join(' > ')}</p>
        <p className="knowledge-evidence-text">{item.text.slice(0, 90)}</p>
        <footer>
          <Tag color={item.reusable ? 'blue' : 'orange'}>
            {REUSE_POLICY_LABEL[item.reuse_policy] ?? item.reuse_policy}
          </Tag>
          {item.needs_manual_review ? <Tag color="red">需人工确认</Tag> : null}
        </footer>
      </article>)}
      {media.length ? <div className="knowledge-media-results">
        <header><b>图片证据</b><span>按 OCR 与章节上下文召回</span></header>
        {media.map((item, index) => <article key={item.media_id} className="knowledge-media-card">
          {item.content_type?.startsWith('image/') ? <img src={`/api/v2/knowledge/media/${item.media_id}/content`} alt={item.context_text || `图片证据 ${index + 1}`} /> : null}
          <div><b>M{index + 1}</b><span>{item.section_path.join(' > ')}</span><p>{item.extracted_text || item.context_text || '未提取到图片文字'}</p></div>
        </article>)}
      </div> : null}
    </div>
  </section>
}
