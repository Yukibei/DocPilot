import type { KeyboardEvent } from 'react'
import type { OperationColumn } from '../types'

interface OperationsTableProps<T> {
  items: T[]
  columns: OperationColumn<T>[]
  selectedId: string
  getId: (item: T) => string
  onSelect: (item: T) => void
}

export function OperationsTable<T>(props: OperationsTableProps<T>) {
  const selectWithKeyboard = (event: KeyboardEvent<HTMLElement>, item: T) => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    props.onSelect(item)
  }
  return <div data-testid="operations-table" className="operations-table" role="table">
    <div className="operations-table-head" role="row">
      {props.columns.map(column => <span key={column.key} role="columnheader">{column.label}</span>)}
    </div>
    <div className="operations-table-body">
      {props.items.map(item => {
        const id = props.getId(item)
        const selected = id === props.selectedId
        return <article key={id} data-testid={`operation-row-${id}`}
          className={`operations-table-row${selected ? ' is-selected' : ''}`}
          role="row" tabIndex={0} aria-selected={selected}
          onClick={() => props.onSelect(item)} onKeyDown={event => selectWithKeyboard(event, item)}>
          {props.columns.map(column => <span key={column.key} className={column.className} role="cell">{column.render(item)}</span>)}
        </article>
      })}
    </div>
  </div>
}
