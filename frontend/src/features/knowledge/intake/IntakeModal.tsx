import {
  BookOutlined,
  FileProtectOutlined,
  GatewayOutlined,
  InboxOutlined,
  PictureOutlined,
  ToolOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { Alert, Modal, Progress, Upload } from 'antd'
import { useEffect, useState } from 'react'
import { useSpace } from '../../spaces/SpaceProvider'
import { createIntakeTask, fetchIntakeTask } from '../api'
import { CadResultSummary } from '../cad/CadResultSummary'
import { STAGE_LABEL, type IngestionReport, type IntakeTask, type SteelCadReport } from '../types'
import {
  DOCUMENT_TYPE_OPTIONS,
  findDocumentType,
  type DocumentIntakeType,
} from './documentTypes'
import './intake.css'

interface Props {
  open: boolean
  initialType?: DocumentIntakeType | null
  onClose(): void
  onCompleted(): void
}

const POLL_INTERVAL = 3000

function requestErrorMessage(cause: unknown, fallback: string): string {
  if (!(cause instanceof Error)) return fallback
  return cause.message === 'Failed to fetch'
    ? '无法连接后端服务，请稍后重试'
    : cause.message
}

function isCadReport(report: IngestionReport | SteelCadReport): report is SteelCadReport {
  return 'domain' in report && report.domain === 'steel_structure'
}

function typeIcon(type: DocumentIntakeType) {
  if (type === 'standard') return <BookOutlined />
  if (type === 'historical_technical_bid') return <FileProtectOutlined />
  if (type === 'construction_method') return <ToolOutlined />
  if (type === 'hazardous_project') return <WarningOutlined />
  if (type === 'cad_drawing') return <GatewayOutlined />
  return <PictureOutlined />
}

export function IntakeModal({ open, initialType = null, onClose, onCompleted }: Props) {
  const { currentSpace } = useSpace()
  const [task, setTask] = useState<IntakeTask | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [documentType, setDocumentType] = useState<DocumentIntakeType | null>(initialType)

  const running = task?.status === 'running'
  const selectedType = findDocumentType(documentType)
  const cadReport = task?.report && isCadReport(task.report) ? task.report : null
  const cadAsset = cadReport && task?.cad_asset?.run.status === 'ready' ? task.cad_asset : null

  useEffect(() => {
    if (open) setDocumentType(initialType)
  }, [open, initialType])

  useEffect(() => {
    if (!task || task.status !== 'running') return
    let alive = true
    const timer = setInterval(async () => {
      try {
        const next = await fetchIntakeTask(task.task_id)
        if (!alive) return
        setTask(next)
        if (next.status === 'completed') onCompleted()
      } catch (cause) {
        if (alive) setError(requestErrorMessage(cause, '任务状态查询失败'))
      }
    }, POLL_INTERVAL)
    return () => { alive = false; clearInterval(timer) }
  }, [task, onCompleted])

  const percent = task?.events.length ? task.events[task.events.length - 1].percent : 0

  return <Modal
    open={open}
    title={cadAsset ? 'CAD 解析结果' : '选择资料类型并导入'}
    onCancel={running ? undefined : () => { setTask(null); setError(null); setDocumentType(null); onClose() }}
    footer={null}
    maskClosable={!running}
    width={800}
  >
    {!task ? <>
      <p className="knowledge-intake-guide">先确定资料用途，系统再进入对应处理管线。</p>
      <div className="knowledge-type-grid">
        {DOCUMENT_TYPE_OPTIONS.map(option => <button
          key={option.key}
          type="button"
          className={`knowledge-type-option${documentType === option.key ? ' is-selected' : ''}${option.available ? '' : ' is-pending'}`}
          onClick={() => { setDocumentType(option.key); setError(null) }}
        >
          <span className="knowledge-type-icon">{typeIcon(option.key)}</span>
          <span><b>{option.label}</b><small>{option.description}</small></span>
          <em>{option.available ? option.pipeline : '解析能力待接入'}</em>
        </button>)}
      </div>
      {selectedType?.available ? <Upload.Dragger
          accept={selectedType.accept}
          maxCount={1}
          showUploadList={false}
          beforeUpload={file => {
            setError(null)
            if (selectedType.key === 'cad_drawing' && !currentSpace) {
              setError('请先选择 CAD 图纸归属的工作空间')
              return false
            }
            createIntakeTask(file as File, selectedType.key, currentSpace?.id)
              .then(setTask)
              .catch(cause => setError(requestErrorMessage(cause, '上传失败')))
            return false
          }}
        >
          <p className="ant-upload-drag-icon"><InboxOutlined /></p>
          <p className="ant-upload-text">导入{selectedType.label}</p>
          <p className="ant-upload-hint">
            支持 {selectedType.accept.split(',').join('、')}。{selectedType.pipeline}。
          </p>
        </Upload.Dragger> : null}
      {!selectedType ? <Alert type="info" showIcon message="请选择上方一种资料类型" /> : null}
      {error ? <Alert type="error" showIcon message={error} style={{ marginTop: 16 }} /> : null}
    </> : cadReport && cadAsset ? <CadResultSummary
      report={cadReport}
      asset={cadAsset}
      spaceId={cadAsset.document.space_id}
    /> : <div className="knowledge-intake-progress">
      <p className="knowledge-intake-filename">{task.filename}</p>
      <Progress
        percent={percent}
        status={task.status === 'failed' ? 'exception' : running ? 'active' : 'success'}
        strokeColor="#2b579a"
      />

      {task.error ? <Alert type="error" showIcon message={task.error} /> : null}

      <div className="knowledge-stage-feed">
        {task.events.map((event, index) => <article key={index} className={`knowledge-stage is-${event.stage}`}>
          <b>{STAGE_LABEL[event.stage] ?? event.stage}</b>
          <span>{event.detail}</span>
        </article>)}
      </div>

      {task.report ? <Alert
        type="success"
        showIcon
        message={isCadReport(task.report)
          ? `钢构解析完成：${task.report.source_file_count} 张图纸，逻辑构件 ${task.report.members.length} 项，轴网组 ${task.report.axis_groups.length} 组`
          : `入库完成：新增切片 ${task.report.chunk_count} 个，媒体 ${task.report.media_count} 个，向量库现有 ${task.report.collection_count} 个点`}
      /> : null}
      {task.report && isCadReport(task.report) && task.cad_asset?.run.status !== 'ready'
        ? <Alert type="info" showIcon message="解析已完成，正在将来源文件和分析产物写入正式资产库" />
        : null}
      {task.report && !isCadReport(task.report) && task.report.analysis ? <section className="knowledge-analysis-report">
        <header>
          <div>
            <b>{task.report.analysis.classification.label}</b>
            <span>{task.report.analysis.classification.title}</span>
          </div>
          <small>分类置信度 {Math.round(task.report.analysis.classification.confidence * 100)}%</small>
        </header>
        <div className="knowledge-analysis-metrics">
          <span>章节路径 <b>{task.report.analysis.chapter_count}</b></span>
          <span>工程实体 <b>{task.report.analysis.entities.length}</b></span>
          <span>质量状态 <b>{task.report.analysis.quality.status === 'passed' ? '通过' : task.report.analysis.quality.status === 'blocked' ? '阻断' : '待复核'}</b></span>
        </div>
        <details>
          <summary>查看实体抽取结果</summary>
          <div className="knowledge-entity-grid">
            {task.report.analysis.entities.map(entity => <div key={entity.key}>
              <span>{entity.label}</span>
              <b>{entity.value ?? entity.placeholder}</b>
            </div>)}
          </div>
        </details>
        {task.report.analysis.quality.issues.length ? <details>
          <summary>查看质量问题（{task.report.analysis.quality.issue_count}）</summary>
          <ul className="knowledge-quality-issues">
            {task.report.analysis.quality.issues.map(issue => <li key={issue.code}>
              <b>{issue.severity === 'critical' ? '阻断' : issue.severity === 'warning' ? '警告' : '提示'}：</b>
              {issue.message} <span>{issue.suggestion}</span>
            </li>)}
          </ul>
        </details> : null}
      </section> : null}
    </div>}
  </Modal>
}
