import type { ReactNode } from 'react'
import type { OperationDetailField } from '../types'

interface OperationsDetailPanelProps {
  code: string
  title: string
  subtitle: string
  fields: OperationDetailField[]
  actions?: ReactNode
}

export function OperationsDetailPanel(props: OperationsDetailPanelProps) {
  return <aside data-testid="operations-detail" className="operations-detail-panel">
    <span>{props.code}</span><h2>{props.title}</h2><p>{props.subtitle}</p><i />
    <dl>{props.fields.map(field => <div key={field.label}><dt>{field.label}</dt><dd>{field.value}</dd></div>)}</dl>
    {props.actions ?? <button type="button">查看详情</button>}
  </aside>
}
