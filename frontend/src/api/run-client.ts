import type { EditPlan } from '../types'

const BASE = '/api'

export type AgentRunStatus =
  | 'queued' | 'running' | 'waiting_confirmation'
  | 'completed' | 'failed' | 'cancelled'

export interface AgentRunBrief {
  run_id: string
  status: AgentRunStatus
  message: string
  assistant_text: string
  plan_id: string
  current_stage: string
  current_detail: string
  error: string
  last_event_seq: number
  created_at: number
  updated_at: number
}

interface ApiEnvelope<T> {
  code: number
  msg?: string
  detail?: { msg?: string }
  data: T
}

export interface AgentRunHandlers {
  onToken?: (text: string) => void
  onStatus?: (stage: string, detail: string, status: string) => void
  onPlan?: (planId: string, plan: EditPlan, assistantText: string) => void
  onFinalText?: (text: string) => void
  onError?: (message: string) => void
  onDone?: () => void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function unwrap<T>(response: Response): Promise<T> {
  const body = await response.json() as ApiEnvelope<T>
  if (!response.ok || body.code !== 0) {
    throw new Error(body.detail?.msg || body.msg || `HTTP ${response.status}`)
  }
  return body.data
}

export async function createAgentRun(
  sid: string,
  message: string,
  assetIds: string[],
  contextFileIds: string[],
): Promise<AgentRunBrief> {
  return unwrap(await fetch(`${BASE}/sessions/${sid}/runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      asset_ids: assetIds,
      context_file_ids: contextFileIds,
    }),
  }))
}

export async function listAgentRuns(sid: string): Promise<AgentRunBrief[]> {
  return unwrap(await fetch(`${BASE}/sessions/${sid}/runs`))
}

export async function cancelAgentRun(sid: string, runId: string): Promise<AgentRunBrief> {
  return unwrap(await fetch(`${BASE}/sessions/${sid}/runs/${runId}/cancel`, { method: 'POST' }))
}

export async function streamAgentRun(
  sid: string,
  runId: string,
  after: number,
  handlers: AgentRunHandlers,
  signal: AbortSignal,
): Promise<void> {
  let cursor = Math.max(0, after)
  while (!signal.aborted) {
    const response = await fetch(
      `${BASE}/sessions/${sid}/runs/${runId}/events?after=${cursor}`,
      { signal },
    )
    if (!response.ok || !response.body) {
      throw new Error(`恢复 Agent Run 失败：HTTP ${response.status}`)
    }
    const result = await consumeStream(response.body, handlers, cursor, signal)
    cursor = result.cursor
    if (result.done || signal.aborted) return
    await new Promise(resolve => window.setTimeout(resolve, 500))
  }
}

async function consumeStream(
  body: ReadableStream<Uint8Array>,
  handlers: AgentRunHandlers,
  initialCursor: number,
  signal: AbortSignal,
): Promise<{ cursor: number; done: boolean }> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let cursor = initialCursor
  let completed = false
  while (!signal.aborted) {
    const chunk = await reader.read()
    if (chunk.done) break
    buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n/g, '\n')
    let separator = buffer.indexOf('\n\n')
    while (separator >= 0) {
      const raw = buffer.slice(0, separator)
      buffer = buffer.slice(separator + 2)
      const parsed = parseEvent(raw)
      if (parsed) {
        cursor = Math.max(cursor, parsed.seq)
        dispatchEvent(parsed.name, parsed.payload, handlers)
        if (parsed.name === 'done') completed = true
      }
      separator = buffer.indexOf('\n\n')
    }
  }
  if (completed) handlers.onDone?.()
  return { cursor, done: completed }
}

interface ParsedEvent {
  seq: number
  name: string
  payload: Record<string, unknown>
}

function parseEvent(raw: string): ParsedEvent | null {
  if (!raw || raw.startsWith(':')) return null
  let seq = 0
  let name = 'message'
  let data = ''
  for (const line of raw.split('\n')) {
    if (line.startsWith('id: ')) seq = Number(line.slice(4).trim()) || 0
    else if (line.startsWith('event: ')) name = line.slice(7).trim()
    else if (line.startsWith('data: ')) data += line.slice(6)
  }
  if (!data) return null
  try {
    const payload: unknown = JSON.parse(data)
    return isRecord(payload) ? { seq, name, payload } : null
  } catch {
    return null
  }
}

function dispatchEvent(
  event: string,
  payload: Record<string, unknown>,
  handlers: AgentRunHandlers,
) {
  if (event === 'token' && typeof payload.text === 'string') {
    handlers.onToken?.(payload.text)
  } else if (event === 'status') {
    handlers.onStatus?.(
      String(payload.stage || 'working'),
      String(payload.detail || '正在处理文档任务'),
      String(payload.activity_status || 'completed'),
    )
  } else if (event === 'plan' && typeof payload.plan_id === 'string' && isRecord(payload.plan)) {
    handlers.onPlan?.(
      payload.plan_id,
      payload.plan as unknown as EditPlan,
      String(payload.assistant_text || ''),
    )
  } else if (event === 'final_text' && typeof payload.text === 'string') {
    handlers.onFinalText?.(payload.text)
  } else if (event === 'error' && typeof payload.message === 'string') {
    handlers.onError?.(payload.message)
  }
}
