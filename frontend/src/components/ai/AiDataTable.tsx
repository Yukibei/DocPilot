import './ai.css'

export interface AiTableData {
  headers: string[]
  rows: string[][]
}

export default function AiDataTable({ headers, rows }: AiTableData) {
  return (
    <div className="ai-data-table" role="region" aria-label="结构化数据表">
      <table>
        <thead><tr>{headers.map((header, index) => <th key={index}>{header}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>{headers.map((_, columnIndex) => <td key={columnIndex}>{row[columnIndex] || ''}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
