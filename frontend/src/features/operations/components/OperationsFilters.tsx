import type { OperationFilter } from '../types'

interface OperationsFiltersProps<T extends string> {
  filters: OperationFilter<T>[]
  active: T
  onChange: (filter: T) => void
}

export function OperationsFilters<T extends string>(props: OperationsFiltersProps<T>) {
  return <div data-testid="operations-filters" className="operations-filters" role="toolbar" aria-label="状态筛选">
    {props.filters.map(filter => <button
      key={filter.key}
      type="button"
      className={props.active === filter.key ? 'is-active' : ''}
      aria-pressed={props.active === filter.key}
      onClick={() => props.onChange(filter.key)}
    >{filter.label}{filter.count === undefined ? '' : ` ${filter.count}`}</button>)}
  </div>
}
