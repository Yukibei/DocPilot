import { ArrowRightOutlined, CheckOutlined, ExclamationCircleOutlined } from '@ant-design/icons'
import './workflow.css'

export type ProcessStepState = 'done' | 'active' | 'blocked' | 'pending'

export interface ModuleProcessStep {
  key: string
  label: string
  detail: string
  state: ProcessStepState
}

interface Props {
  steps: ModuleProcessStep[]
}

export function ModuleProcess({ steps }: Props) {
  return <nav className="module-process" aria-label="模块处理流程">
    {steps.map((step, index) => <span key={step.key} className={`module-process-step is-${step.state}`}>
      <span className="module-process-index">
        {step.state === 'done' ? <CheckOutlined /> : step.state === 'blocked' ? <ExclamationCircleOutlined /> : String(index + 1).padStart(2, '0')}
      </span>
      <span className="module-process-copy"><b>{step.label}</b><small>{step.detail}</small></span>
      {index < steps.length - 1 ? <ArrowRightOutlined className="module-process-arrow" /> : null}
    </span>)}
  </nav>
}
