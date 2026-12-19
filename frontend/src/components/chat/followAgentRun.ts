import { api } from '../../api/legacy-client'
import { streamAgentRun } from '../../api/run-client'
import type { AgentExecutionStep, ChatMessage, EditPlan } from '../../types'

export function agentStageLabel(stage: string, detail: string): string {
  if (stage === 'reading') return '正在读取招标文件并识别正文结构…'
  if (stage === 'understanding') return detail || '正在归纳招标章节与要求…'
  if (stage === 'retrieving') return '正在从知识库检索可引用证据…'
  if (stage === 'drafting') return '正在按章节组织应答草稿…'
  if (stage === 'verifying') return '正在核验引用、数字和未支持断言…'
  if (stage === 'assembling') return '正在组装 Word 文档…'
  if (stage === 'done') return '处理完成，正在刷新结果…'
  if (stage === 'read_blocks') return '正在阅读文档内容…'
  if (stage === 'llm_request') return '正在结合文档和参考资料分析要求…'
  if (stage === 'search_text') return '正在检索定位…'
  if (stage === 'read_formats') return '正在分析模板格式…'
  if (stage === 'locate_reference_section') return '正在定位参考资料的章节边界…'
  if (stage === 'read_reference_section') return '正在按顺序连续读取章节原文…'
  if (stage === 'search_reference_text') return '正在核对关键词与来源证据…'
  if (stage === 'plan_invalid') return '计划校验未通过，正在修正…'
  return detail
}

function agentStageTitle(stage: string): string {
  const titles: Record<string, string> = {
    queued: '接收任务', llm_request: '理解任务', reading: '读取文档',
    understanding: '提取要求', retrieving: '检索知识库', drafting: '编写章节',
    verifying: '核验事实与引用', assembling: '组装 Word', done: '完成任务',
    converting: '转换文档格式', parsing: '解析并切片', tagging: '标注知识标签',
    manifest: '生成知识清单', importing: '写入知识库', indexing: '更新向量索引',
    read_blocks: '读取文档内容', search_text: '定位文档内容', read_formats: '核对文档格式',
    locate_reference_section: '定位参考章节', read_reference_section: '读取参考原文',
    search_reference_text: '核对来源证据', plan_invalid: '修正执行计划', plan_ready: '生成执行计划',
  }
  return titles[stage] || '执行任务'
}

function updateSteps(
  current: AgentExecutionStep[], stage: string, detail: string, status: string,
): AgentExecutionStep[] {
  const steps = current.map(step => ({ ...step }))
  const last = steps[steps.length - 1]
  if (last && last.stage === stage) {
    last.detail = detail || last.detail
    last.status = status === 'failed' ? 'failed' : status === 'completed' ? 'completed' : 'running'
    return steps
  }
  if (last?.status === 'running') last.status = 'completed'
  steps.push({
    id: `${stage}-${steps.length}`,
    stage,
    title: agentStageTitle(stage),
    detail: detail || agentStageLabel(stage, detail),
    status: status === 'failed' ? 'failed' : status === 'completed' ? 'completed' : 'running',
    timestamp: Date.now(),
  })
  return steps
}

export interface RunFollowerOptions {
  sid: string
  runId: string
  assistantId: string
  after: number
  initialText?: string
  signal: AbortSignal
  patchMessage: (id: string, patch: Partial<ChatMessage>) => void
  refreshActivities: () => Promise<void>
}

export async function followAgentRun(options: RunFollowerOptions): Promise<ChatMessage[]> {
  const {
    sid, runId, assistantId, after, initialText = '', signal,
    patchMessage, refreshActivities,
  } = options
  let accumulated = initialText
  let executionSteps: AgentExecutionStep[] = []
  await streamAgentRun(sid, runId, after, {
    onToken: token => {
      accumulated += token
      patchMessage(assistantId, { content: accumulated })
    },
    onStatus: (stage, detail, status) => {
      executionSteps = updateSteps(executionSteps, stage, detail, status)
      patchMessage(assistantId, {
        statusLine: agentStageLabel(stage, detail),
        executionSteps,
      })
      void refreshActivities()
    },
    onPlan: (planId: string, plan: EditPlan, assistantText: string) => {
      patchMessage(assistantId, {
        content: assistantText || accumulated || plan.summary,
        plan_id: planId,
        plan,
        plan_status: 'draft',
        streaming: false,
        statusLine: undefined,
      })
    },
    onFinalText: result => {
      executionSteps = executionSteps.map(step => (
        step.status === 'running' ? { ...step, status: 'completed' } : step
      ))
      patchMessage(assistantId, {
        content: result || accumulated, streaming: false, statusLine: undefined, executionSteps,
      })
    },
    onError: error => {
      executionSteps = executionSteps.map((step, index) => (
        index === executionSteps.length - 1 ? { ...step, status: 'failed' } : step
      ))
      patchMessage(assistantId, {
        content: `${accumulated ? `${accumulated}\n` : ''}${error}`,
        streaming: false, statusLine: undefined, executionSteps,
      })
    },
  }, signal)
  const history = await api.getMessages(sid)
  let assistantIndex = -1
  for (let index = history.length - 1; index >= 0; index -= 1) {
    if (history[index].role === 'assistant') {
      assistantIndex = index
      break
    }
  }
  if (assistantIndex >= 0 && executionSteps.length > 0) {
    history[assistantIndex] = { ...history[assistantIndex], executionSteps }
  }
  return history
}
