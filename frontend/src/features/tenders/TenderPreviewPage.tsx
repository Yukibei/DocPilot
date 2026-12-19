import {
  CheckCircleFilled,
  CloudUploadOutlined,
  DownloadOutlined,
  FilePdfOutlined,
  FileWordOutlined,
} from '@ant-design/icons'
import { useRef, useState } from 'react'
import { useSpace } from '../spaces/SpaceProvider'
import { ModuleProcess } from '../workflow/ModuleProcess'
import type { TenderPreviewDocumentKind } from './types'
import { useTenderPreview } from './useTenderPreview'
import './tender-preview.css'

const documentNotes: Record<TenderPreviewDocumentKind, string> = {
  mandatory_clauses: '51 条语义候选 · 保留页码证据与人工复核提示',
  evaluation_chapter: '第三章 PDF 第 55–90 页 · 原页清晰嵌入',
  bid_draft: '参照第九章结构 · 未知投标人信息均保留占位符',
}

const stages = [
  '读取 PDF 页面与版面结构',
  '归并“必须”条款风险证据',
  '提取第三章评标办法',
  '按第九章结构编制投标文件',
]

function formatSize(value: number): string {
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  return `${String(minutes).padStart(2, '0')}:${String(remainder).padStart(2, '0')}`
}

export default function TenderPreviewPage() {
  const { currentSpace, loading } = useSpace()
  const { task, uploading, error, submit, reset } = useTenderPreview(currentSpace?.id)
  const [selected, setSelected] = useState<File | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const busy = uploading || task?.status === 'processing'
  const sourceName = selected?.name ?? task?.source_filename
  const sourceSize = selected?.size ?? task?.source_size_bytes
  const taskState = task?.status === 'succeeded'
    ? '文件已生成'
    : busy ? 'AI 正在处理' : '任务就绪'

  const choose = (file: File | undefined) => {
    if (!file) return
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) return
    setSelected(file)
    reset()
  }

  const start = async () => {
    if (!selected || busy) return
    await submit(selected)
  }

  return <main className="tender-preview-page page-enter" data-testid="tender-preview-page">
    <header className="tender-preview-heading">
      <div>
        <span>INTELLIGENT TENDER DESK / LIVE JOB</span>
        <h1>专项三文件处理</h1>
        <p>上传招标文件，抽取必须条款、第三章并编制投标文件。</p>
      </div>
      <strong className={busy ? 'is-running' : ''}><i /> {taskState}</strong>
    </header>

    <ModuleProcess steps={[
      { key: 'upload', label: '上传招标文件', detail: sourceName ? 'PDF 已选择' : '等待 PDF 文件', state: sourceName ? 'done' as const : 'active' as const },
      { key: 'parse', label: '解析条款', detail: task ? '页面和条款处理中' : '提交后自动开始', state: task ? 'active' as const : 'pending' as const },
      { key: 'extract', label: '提取评标要求', detail: task?.documents.length ? '已输出部分成果' : '等待第三章提取', state: task?.documents.length ? 'done' as const : 'pending' as const },
      { key: 'draft', label: '形成编制稿', detail: task?.status === 'succeeded' ? '三份文件可下载' : '等待处理完成', state: task?.status === 'succeeded' ? 'done' as const : 'pending' as const },
    ]} />

    <section className="tender-preview-grid">
      <div className="tender-intake-panel">
        <header><span>01</span><div><b>源文件接收</b><small>SOURCE INTAKE</small></div></header>
        <button
          type="button"
          className={`tender-dropzone${sourceName ? ' has-file' : ''}`}
          disabled={busy || loading}
          onClick={() => inputRef.current?.click()}
          onDragOver={event => event.preventDefault()}
          onDrop={event => { event.preventDefault(); choose(event.dataTransfer.files[0]) }}
        >
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf,.pdf"
            onChange={event => choose(event.target.files?.[0])}
          />
          {sourceName && sourceSize ? <>
            <FilePdfOutlined />
            <span><b>{sourceName}</b><small>{formatSize(sourceSize)} · {task ? taskState : '等待提交'}</small></span>
          </> : <>
            <CloudUploadOutlined />
            <span><b>选择或拖入 PDF</b><small>系统将自动解析页面、章节与关键条款</small></span>
          </>}
        </button>
        <button
          type="button"
          className="tender-submit"
          disabled={!selected || busy || loading || !currentSpace}
          onClick={start}
        >
          {busy ? '任务处理中…' : '提交智能处理请求'}
        </button>
        {error ? <p className="tender-error" role="alert">{error}</p> : null}
        <dl className="tender-intake-meta">
          <div><dt>运行空间</dt><dd>{currentSpace?.name ?? '正在加载…'}</dd></div>
          <div><dt>输出格式</dt><dd>Microsoft Word · 3 份</dd></div>
          <div><dt>证据范围</dt><dd>原 PDF 页码 + 语义段落</dd></div>
        </dl>
      </div>

      <div className="tender-process-panel">
        <header>
          <span>02</span>
          <div><b>处理轨迹</b><small>PROCESS TRACE</small></div>
          <em>{task?.progress ?? 0}%</em>
        </header>
        <div className="tender-progress"><i style={{ width: `${task?.progress ?? 0}%` }} /></div>
        <p className="tender-stage">{task?.stage ?? '等待源文件提交'}</p>
        <div className="tender-runtime">
          <span><b>{formatTime(task?.elapsed_seconds ?? 0)}</b><small>已运行</small></span>
          <span><b>{task ? formatTime(task.total_duration_seconds) : '--:--'}</b><small>动态估算</small></span>
          <span><b>{task?.next_release_seconds === null ? '已完成' : task ? formatTime(task.next_release_seconds) : '--:--'}</b><small>下一份文件</small></span>
        </div>
        <ol>
          {stages.map((stage, index) => {
            const threshold = 10 + index * 23
            const done = (task?.progress ?? 0) >= threshold
            return <li key={stage} className={done ? 'is-done' : ''}>
              <span>{done ? <CheckCircleFilled /> : String(index + 1).padStart(2, '0')}</span>
              <div><b>{stage}</b><small>{done ? '已完成' : index === 0 && task ? '执行中' : '等待前序步骤'}</small></div>
            </li>
          })}
        </ol>
      </div>

      <div className="tender-output-panel">
        <header><span>03</span><div><b>成果文件</b><small>DELIVERABLES</small></div></header>
        <div className="tender-output-list">
          {([
            ['mandatory_clauses', '招标文件结构化解析报告'],
            ['evaluation_chapter', '第三章评标办法'],
            ['bid_draft', '投标文件编制稿'],
          ] as const).map(([kind, label], index) => {
            const document = task?.documents.find(item => item.kind === kind)
            const releaseAt = task?.release_schedule_seconds[index]
            const remaining = releaseAt === undefined || !task
              ? null
              : Math.max(0, releaseAt - task.elapsed_seconds)
            return <article key={kind} className={document ? '' : 'is-pending'}>
              <span>{String(index + 1).padStart(2, '0')}</span>
              <FileWordOutlined />
              <div>
                <b>{document?.filename ?? label}</b>
                <small>{document ? documentNotes[kind] : task && remaining !== null ? `正在生成 · 预计 ${formatTime(remaining)} 后更新` : '等待处理任务启动'}</small>
              </div>
              {document ? <a href={document.download_url} download><DownloadOutlined /> 下载</a> : null}
            </article>
          })}
        </div>
      </div>
    </section>
  </main>
}
