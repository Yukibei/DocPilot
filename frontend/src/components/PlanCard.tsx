import { useMemo, useState } from 'react'
import {
  Alert, App, Button, Card, Checkbox, Form, Input, Radio, Space, Tag, Typography,
} from 'antd'
import { CheckOutlined, CloseOutlined } from '@ant-design/icons'
import type { EditPlan, Operation } from '../types'
import { api } from '../api/legacy-client'
import { errorMessage } from '../utils/errors'
import { SourceEvidencePanel } from './plan/SourceEvidencePanel'

const POS_CN: Record<string, string> = {
  before: '之前', after: '之后', replace: '（替换该块）',
  doc_start: '文档开头', doc_end: '文档末尾',
}

function blkRange(s: string, e: string): string {
  return s === e ? s : `${s}~${e}`
}

function opDesc(op: Operation, fname: (fid: string) => string): string {
  switch (op.op) {
    case 'copy_blocks':
      return `复制《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)} → 《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}${op.polish?.enabled ? '，并润色' : ''}`
    case 'move_blocks':
      return `移动《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)} → 《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}${op.polish?.enabled ? '，并润色' : ''}`
    case 'delete_blocks':
      return `删除《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)}`
    case 'polish_text':
      return `润色《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)}：${op.instruction}`
    case 'replace_text':
      return `在《${fname(op.file_id)}》中把「${op.find}」替换为「${op.replace}」${op.max_count ? `（最多${op.max_count}处）` : '（全部）'}`
    case 'insert_paragraphs':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入 ${op.texts?.length || 0} 个段落`
    case 'insert_image':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入图片 ${op.asset_id}${op.caption ? `，说明：${op.caption}` : ''}`
    case 'insert_table':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入表格${op.title ? `「${op.title}」` : ''}（${op.cells?.length || 0} 行）`
    case 'insert_toc':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入目录${op.title ? `「${op.title}」` : ''}（${op.levels || '1-3'}级）`
    case 'insert_formula':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入${op.display ? '独立' : '行内'}公式：${op.latex}`
    case 'insert_footnote':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}段落末尾插入脚注：${op.text}`
    case 'insert_caption':
      return `在《${fname(op.target.file_id)}》${op.target.anchor || ''}${POS_CN[op.target.position] || ''}插入${op.seq_name === 'Figure' ? '图' : '表'}题注：${op.caption_text}`
    case 'text_to_table':
      return `把《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)} 的文本转换为 ${op.cells?.length || 0} 行表格`
    case 'table_to_text':
      return `把《${fname(op.file_id)}》表格 ${op.table} 转换为 ${op.texts?.length || 0} 段文字`
    case 'update_cells':
      return `修改《${fname(op.file_id)}》表格 ${op.table} 的 ${op.updates?.length || 0} 个单元格`
    case 'unmerge_table':
      return `拆分《${fname(op.file_id)}》表格 ${op.table} 中的合并单元格`
    case 'apply_format_preset':
      return `对《${fname(op.source.file_id)}》${blkRange(op.source.start, op.source.end)} 应用 ${op.preset} 格式预设${op.override ? '（按模板参数）' : ''}`
    default:
      return JSON.stringify(op)
  }
}

const STATUS_TAG: Record<string, { color: string; text: string }> = {
  draft: { color: 'processing', text: '待确认' },
  running: { color: 'processing', text: '执行中' },
  executed: { color: 'success', text: '已执行' },
  rejected: { color: 'default', text: '已放弃' },
  failed: { color: 'error', text: '执行失败' },
}

const wait = (ms: number) => new Promise(resolve => window.setTimeout(resolve, ms))

export default function PlanCard(props: {
  sid: string
  planId: string
  plan: EditPlan
  status: string
  fileNames: Record<string, string>
  onResult: (r: {
    kind: 'executed' | 'need_more' | 'need_chat'
    planId?: string
    plan?: EditPlan
    affected?: { file_id: string; new_version: number }[]
    warnings?: string[]
    text?: string
  }) => void
  onStatusChange: (planId: string, status: string) => void
}) {
  const { message } = App.useApp()
  const { sid, planId, plan, status, fileNames, onResult, onStatusChange } = props
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const fname = (fid: string) => fileNames[fid] || fid
  const tag = STATUS_TAG[status] || STATUS_TAG.draft
  const actionable = status === 'draft'

  // 逐条接受/拒绝：默认全选；缺参计划先补参不提供勾选（精化后下标会失效）
  const selectable = plan.missing_info.length === 0 && plan.operations.length > 1
  const [picked, setPicked] = useState<number[]>(plan.operations.map((_, i) => i))

  const requiredKeys = useMemo(
    () => plan.missing_info.filter(m => m.required).map(m => m.key),
    [plan],
  )

  const pollJob = async (jobId: string) => {
    for (let i = 0; i < 180; i += 1) {
      const job = await api.getJob(sid, jobId)
      if (job.status === 'succeeded') {
        onStatusChange(planId, 'executed')
        onResult({
          kind: 'executed',
          affected: job.affected_files,
          warnings: job.warnings,
          planId: job.plan_id,
        })
        return
      }
      if (job.status === 'failed') {
        onStatusChange(planId, 'failed')
        message.error(job.error || '执行失败')
        return
      }
      await wait(1000)
    }
    message.warning('后台执行仍在继续，稍后可刷新会话查看结果')
  }

  const confirm = async () => {
    let answers: Record<string, string> = {}
    if (plan.missing_info.length) {
      try {
        answers = await form.validateFields()
      } catch { return }
    }
    if (selectable && picked.length === 0) {
      message.warning('至少勾选一项操作，或点击"放弃"')
      return
    }
    setLoading(true)
    try {
      const selected = selectable && picked.length < plan.operations.length
        ? [...picked].sort((a, b) => a - b)
        : undefined
      const r = await api.confirmPlan(sid, planId, answers, selected, true)
      if (r.queued && r.job_id) {
        onStatusChange(planId, 'running')
        message.success('已开始后台执行')
        void pollJob(r.job_id).catch(e => {
          onStatusChange(planId, 'failed')
          message.error(errorMessage(e, '查询执行进度失败'))
        })
      } else if (r.executed) {
        onStatusChange(planId, 'executed')
        onResult({ kind: 'executed', affected: r.affected_files, warnings: r.warnings, planId: r.plan_id })
      } else if (r.need_more && r.plan && r.plan_id) {
        onStatusChange(planId, 'rejected')
        onResult({ kind: 'need_more', planId: r.plan_id, plan: r.plan })
      } else {
        onResult({ kind: 'need_chat', text: r.assistant_text || '需要更多信息，请在对话中补充说明。' })
      }
    } catch (e) {
      onStatusChange(planId, 'failed')
      message.error(errorMessage(e, '执行失败'))
    } finally {
      setLoading(false)
    }
  }

  const reject = async () => {
    try {
      await api.rejectPlan(sid, planId)
      onStatusChange(planId, 'rejected')
    } catch (e) {
      message.error(errorMessage(e))
    }
  }

  const toggle = (i: number, on: boolean) =>
    setPicked(ps => (on ? [...ps, i] : ps.filter(x => x !== i)))

  return (
    <Card
      size="small"
      className="ai-plan-card"
      title={
        <Space>
          <Tag color={tag.color}>{tag.text}</Tag>
          <Typography.Text strong>修改计划</Typography.Text>
          {selectable && actionable && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              （可取消勾选不想执行的操作）
            </Typography.Text>
          )}
        </Space>
      }
    >
      <Typography.Paragraph style={{ marginBottom: 8 }}>{plan.summary}</Typography.Paragraph>

      <SourceEvidencePanel evidence={plan.source_evidence || []} />

      {selectable && actionable ? (
        <div style={{ margin: '4px 0 8px' }}>
          {plan.operations.map((op, i) => (
            <div key={i} style={{ marginBottom: 4, fontSize: 13, display: 'flex', gap: 6 }}>
              <Checkbox
                checked={picked.includes(i)}
                onChange={e => toggle(i, e.target.checked)}
              />
              <span style={{ opacity: picked.includes(i) ? 1 : 0.45 }}>
                {i + 1}. {opDesc(op, fname)}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <ol style={{ paddingLeft: 20, margin: '4px 0' }}>
          {plan.operations.map((op, i) => (
            <li key={i} style={{ marginBottom: 2, fontSize: 13 }}>{opDesc(op, fname)}</li>
          ))}
        </ol>
      )}

      {plan.risk_notes && (
        <Alert type="warning" showIcon title={plan.risk_notes} style={{ marginBottom: 8 }} />
      )}

      {plan.missing_info.length > 0 && actionable && (
        <>
          <Alert
            type="info" showIcon style={{ marginBottom: 8 }}
            title="需要你补充以下信息后才能执行（防止理解偏差）"
          />
          <Form form={form} layout="vertical" size="small" className="plan-missing-form">
            {plan.missing_info.map(mi => (
              <Form.Item
                key={mi.key}
                name={mi.key}
                label={
                  <span className="plan-missing-question">{mi.question}</span>
                }
                rules={mi.required ? [{ required: true, message: '此项必填' }] : []}
              >
                {mi.kind === 'choice' && mi.options.length ? (
                  <Radio.Group className="plan-missing-options">
                    {mi.options.map(o => (
                      <Radio key={o} value={o} className="plan-missing-option">
                        {o}
                      </Radio>
                    ))}
                  </Radio.Group>
                ) : (
                  <Input placeholder="请输入" allowClear />
                )}
              </Form.Item>
            ))}
          </Form>
        </>
      )}

      {actionable && (
        <Space>
          <Button
            data-testid="plan-confirm"
            type="primary"
            icon={<CheckOutlined />}
            loading={loading}
            onClick={confirm}
          >
            {plan.missing_info.length
              ? '提交并执行'
              : selectable && picked.length < plan.operations.length
                ? `执行选中 ${picked.length}/${plan.operations.length} 项`
                : '确认执行'}
          </Button>
          <Button icon={<CloseOutlined />} disabled={loading} onClick={reject}>放弃</Button>
          {requiredKeys.length > 0 && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              带 * 项必填
            </Typography.Text>
          )}
        </Space>
      )}
    </Card>
  )
}
