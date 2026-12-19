import type { ReactNode } from 'react'
import AiCodeBlock from './AiCodeBlock'
import AiDataTable from './AiDataTable'
import './ai.css'

function inlineText(value: string): ReactNode[] {
  const parts = value.split(/(`[^`]+`)/g)
  return parts.map((part, index) => part.startsWith('`') && part.endsWith('`')
    ? <code key={index}>{part.slice(1, -1)}</code>
    : <span key={index}>{part}</span>)
}

function tableCells(line: string): string[] {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim())
}

function tableFrom(lines: string[]): { headers: string[]; rows: string[][] } | null {
  if (lines.length < 2 || !lines[0].includes('|')) return null
  const separators = tableCells(lines[1])
  if (!separators.length || !separators.every(cell => /^:?-{3,}:?$/.test(cell))) return null
  const headers = tableCells(lines[0])
  if (headers.length !== separators.length) return null
  return { headers, rows: lines.slice(2).map(tableCells) }
}

function splitStructuredRow(line: string): string[] {
  const tabbed = line.trim().split(/\t+/).map(cell => cell.trim()).filter(Boolean)
  if (tabbed.length > 1) return tabbed
  return line.trim().split(/\s{2,}/).map(cell => cell.trim()).filter(Boolean)
}

function evidenceFrom(lines: string[], key: string): ReactNode | null {
  const match = lines[0]?.match(/^(\[E\d+\])\s*(.*?)\s*·\s*(table:\S+)$/)
  if (!match) return null
  const body = lines.slice(1).filter(Boolean)
  if (body.length < 2) return null
  const headers = splitStructuredRow(body[0])
  const rows = body.slice(1).map(splitStructuredRow)
  if (headers.length < 2 || rows.length === 0 || rows.some(row => row.length < 2)) return null
  return (
    <section className="ai-evidence" key={key}>
      <div className="ai-evidence-head">
        <span className="ai-evidence-badge">{match[1]}</span>
        <span className="ai-evidence-path">{match[2]}</span>
        <span className="ai-evidence-locator">{match[3]}</span>
      </div>
      <AiDataTable headers={headers} rows={rows} />
    </section>
  )
}

function paragraphs(value: string, keyPrefix: string): ReactNode[] {
  return value.split(/\n{2,}/).map((block, index) => {
    const lines = block.split('\n')
    const evidence = evidenceFrom(lines, `${keyPrefix}-evidence-${index}`)
    if (evidence) return evidence
    const table = tableFrom(lines)
    if (table) return <AiDataTable key={`${keyPrefix}-${index}`} headers={table.headers} rows={table.rows} />
    if (lines.length > 1 && lines.every(line => /^[-*]\s+/.test(line))) {
      return <ul key={`${keyPrefix}-${index}`}>{lines.map((line, lineIndex) => <li key={lineIndex}>{inlineText(line.replace(/^[-*]\s+/, ''))}</li>)}</ul>
    }
    return <p key={`${keyPrefix}-${index}`}>{lines.map((line, lineIndex) => (
      <span key={lineIndex}>{inlineText(line)}{lineIndex < lines.length - 1 ? <br /> : null}</span>
    ))}</p>
  })
}

function responseBlocks(value: string): ReactNode[] {
  const result: ReactNode[] = []
  const matcher = /```([^\n]*)\n([\s\S]*?)```/g
  let cursor = 0
  let match: RegExpExecArray | null
  while ((match = matcher.exec(value)) !== null) {
    if (match.index > cursor) result.push(...paragraphs(value.slice(cursor, match.index), `prose-${cursor}`))
    result.push(<AiCodeBlock key={`code-${match.index}`} language={match[1].trim()} code={match[2].trimEnd()} />)
    cursor = matcher.lastIndex
  }
  if (cursor < value.length) result.push(...paragraphs(value.slice(cursor), `prose-${cursor}`))
  return result
}

export function AiResponse({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <div className={`ai-response${streaming ? ' is-streaming' : ''}`}>
      {text ? responseBlocks(text) : null}
      {streaming ? <span className="ai-caret" aria-label="正在输出" /> : null}
    </div>
  )
}

export function AiStatusText({ children }: { children: ReactNode }) {
  return <span className="ai-status-text">{children}</span>
}
