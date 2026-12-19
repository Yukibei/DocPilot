import { useEffect, useMemo, useState } from 'react'
import {
  CheckCircleFilled, DownOutlined, LoadingOutlined, SearchOutlined,
} from '@ant-design/icons'
import type { AgentExecutionStep } from '../../types'
import './ai.css'

const SEARCH_STAGES = new Set(['retrieving', 'search_text', 'search_reference_text', 'indexing'])

function StepIcon({ step }: { step: AgentExecutionStep }) {
  if (step.status === 'completed') return <CheckCircleFilled className="ai-reason-step-icon is-done" />
  if (step.status === 'failed') return <span className="ai-reason-step-icon is-failed">!</span>
  return <LoadingOutlined className="ai-reason-step-icon is-running" />
}

export default function AiTaskReasoning(props: {
  steps: AgentExecutionStep[]
  active: boolean
}) {
  const { steps, active } = props
  const [expanded, setExpanded] = useState(active)
  useEffect(() => setExpanded(active), [active])
  const completed = useMemo(() => steps.filter(step => step.status === 'completed').length, [steps])
  const failed = steps.some(step => step.status === 'failed')
  const current = [...steps].reverse().find(step => step.status === 'running')

  return (
    <section className={`ai-reasoning${active ? ' is-active' : ''}`}>
      <button
        type="button"
        className="ai-reasoning-head"
        aria-expanded={expanded}
        onClick={() => setExpanded(value => !value)}
      >
        <span className={`ai-reasoning-label${active ? ' is-shimmer' : ''}`}>
          {active ? current?.title || '正在制定执行步骤' : failed ? '任务执行失败' : '已完成执行过程'}
        </span>
        <span className="ai-reasoning-count">{completed}/{steps.length}</span>
        <DownOutlined className="ai-reasoning-chevron" />
      </button>
      <div className={`ai-reasoning-collapse${expanded ? '' : ' is-collapsed'}`}>
        <div className="ai-reasoning-inner">
          <ol className="ai-reasoning-list">
            {steps.map(step => (
              <li key={step.id} className={`ai-reason-step is-${step.status}`}>
                <StepIcon step={step} />
                <div className="ai-reason-step-copy">
                  <b>{step.title}</b>
                  <span>{step.detail}</span>
                  {SEARCH_STAGES.has(step.stage) ? (
                    <span className={`ai-search-action is-${step.status}`}>
                      {step.status === 'running' ? <LoadingOutlined /> : <SearchOutlined />}
                      {step.status === 'running' ? '正在检索并核对来源' : '检索结果已用于当前任务'}
                    </span>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  )
}
