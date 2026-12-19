import type {
  AffectedFile,
  AgentExecutionStep,
  AssetBrief,
  ChatMessage,
  DiffResponse,
  EditPlan,
  EditorActivity,
  ExecutionJob,
  FileBrief,
  SessionBrief,
} from '../types'

type ChatMessageResponse = ChatMessage & { execution_steps?: AgentExecutionStep[] }

const BASE = '/api'

interface ApiEnvelope<T> {
  code: number
  msg?: string
  detail?: { msg?: string }
  data: T
}

export interface UploadProgress {
  loaded: number
  total: number
  percent: number
}

type UploadProgressHandler = (progress: UploadProgress) => void

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function extractErrorMessage(value: unknown, fallback: string): string {
  if (!isRecord(value)) return fallback
  const detail = value.detail
  if (isRecord(detail) && typeof detail.msg === 'string') return detail.msg
  return typeof value.msg === 'string' ? value.msg : fallback
}

async function unwrap<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`
    try {
      msg = extractErrorMessage(await resp.json(), msg)
    } catch { /* ignore */ }
    throw new Error(msg)
  }
  const body = await resp.json() as ApiEnvelope<T>
  if (body.code !== 0) throw new Error(body.msg || '请求失败')
  return body.data
}

function uploadForm<T>(
  url: string,
  files: File[],
  onProgress?: UploadProgressHandler,
): Promise<T> {
  const form = new FormData()
  files.forEach(file => form.append('files', file))
  return new Promise<T>((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', url)
    request.timeout = 10 * 60 * 1000
    request.upload.onprogress = event => {
      if (!onProgress || !event.lengthComputable) return
      onProgress({
        loaded: event.loaded,
        total: event.total,
        percent: Math.min(100, Math.round((event.loaded / event.total) * 100)),
      })
    }
    request.onerror = () => reject(new Error('网络连接失败'))
    request.ontimeout = () => reject(new Error('文件处理超时'))
    request.onload = () => {
      let body: ApiEnvelope<T>
      try {
        body = JSON.parse(request.responseText) as ApiEnvelope<T>
      } catch {
        reject(new Error(`HTTP ${request.status || 500}`))
        return
      }
      if (request.status < 200 || request.status >= 300 || body.code !== 0) {
        reject(new Error(extractErrorMessage(body, `HTTP ${request.status}`)))
        return
      }
      resolve(body.data)
    }
    request.send(form)
  })
}

export const api = {
  async createSession(): Promise<string> {
    const d = await unwrap<{ session_id: string }>(await fetch(`${BASE}/sessions`, { method: 'POST' }))
    return d.session_id
  },

  async listSessions(): Promise<SessionBrief[]> {
    return unwrap(await fetch(`${BASE}/sessions`))
  },

  async getSession(sid: string): Promise<SessionBrief> {
    return unwrap(await fetch(`${BASE}/sessions/${sid}`))
  },

  async deleteSession(sid: string): Promise<void> {
    await unwrap(await fetch(`${BASE}/sessions/${sid}`, { method: 'DELETE' }))
  },

  async getMessages(sid: string): Promise<ChatMessage[]> {
    const messages = await unwrap<ChatMessageResponse[]>(await fetch(`${BASE}/sessions/${sid}/messages`))
    return messages.map(({ execution_steps: executionSteps, ...message }) => ({
      ...message,
      executionSteps: executionSteps || message.executionSteps,
    }))
  },

  async getActivities(sid: string): Promise<EditorActivity[]> {
    return unwrap(await fetch(`${BASE}/sessions/${sid}/activities`))
  },

  async createBlankDocument(sid: string, name = 'AI生成文档.docx'): Promise<FileBrief> {
    const query = new URLSearchParams({ name })
    return unwrap(await fetch(`${BASE}/sessions/${sid}/files/create?${query}`, { method: 'POST' }))
  },

  async uploadFiles(
    sid: string,
    files: File[],
    onProgress?: UploadProgressHandler,
  ): Promise<FileBrief[]> {
    return uploadForm(`${BASE}/sessions/${sid}/files`, files, onProgress)
  },

  async uploadAssets(
    sid: string,
    files: File[],
    onProgress?: UploadProgressHandler,
  ): Promise<AssetBrief[]> {
    return uploadForm(`${BASE}/sessions/${sid}/assets`, files, onProgress)
  },

  async uploadReferences(
    sid: string,
    files: File[],
    onProgress?: UploadProgressHandler,
  ): Promise<AssetBrief[]> {
    return uploadForm(`${BASE}/sessions/${sid}/assets/references`, files, onProgress)
  },

  async listFiles(sid: string): Promise<FileBrief[]> {
    return unwrap(await fetch(`${BASE}/sessions/${sid}/files`))
  },

  async deleteFile(sid: string, fid: string): Promise<void> {
    await unwrap(await fetch(`${BASE}/sessions/${sid}/files/${fid}`, { method: 'DELETE' }))
  },

  async rollback(sid: string, fid: string, toVersion: number): Promise<FileBrief> {
    return unwrap(await fetch(`${BASE}/sessions/${sid}/files/${fid}/rollback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ to_version: toVersion }),
    }))
  },

  async confirmPlan(
    sid: string,
    pid: string,
    answers: Record<string, string>,
    selectedOps?: number[],
    asyncMode = false,
  ) {
    return unwrap<{
      executed: boolean
      queued?: boolean
      job_id?: string
      plan_id?: string
      affected_files?: AffectedFile[]
      warnings?: string[]
      need_more?: boolean
      plan?: EditPlan
      need_chat?: boolean
      assistant_text?: string
    }>(await fetch(`${BASE}/sessions/${sid}/plans/${pid}/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        answers,
        async_mode: asyncMode,
        ...(selectedOps ? { selected_ops: selectedOps } : {}),
      }),
    }))
  },

  async getJob(sid: string, jobId: string): Promise<ExecutionJob> {
    return unwrap(await fetch(`${BASE}/sessions/${sid}/jobs/${jobId}`))
  },

  async rejectPlan(sid: string, pid: string) {
    return unwrap(await fetch(`${BASE}/sessions/${sid}/plans/${pid}/reject`, { method: 'POST' }))
  },

  async diffVersions(
    sid: string,
    fid: string,
    oldVersion: number,
    newVersion: number,
  ): Promise<DiffResponse> {
    return unwrap(await fetch(
      `${BASE}/sessions/${sid}/files/${fid}/diff?old_version=${oldVersion}&new_version=${newVersion}`,
    ))
  },

  contentUrl(sid: string, fid: string, format: 'docx' | 'pdf', version?: number): string {
    const v = version ? `&version=${version}` : ''
    return `${BASE}/sessions/${sid}/files/${fid}/content?format=${format}${v}`
  },

  downloadUrl(sid: string, fid: string, version?: number): string {
    const v = version ? `?version=${version}` : ''
    return `${BASE}/sessions/${sid}/files/${fid}/download${v}`
  },
}

/** POST + SSE 流解析（EventSource 不支持 POST，手动解析 text/event-stream） */
export async function chatStream(
  sid: string,
  message: string,
  assetIds: string[],
  handlers: {
    onToken?: (text: string) => void
    onStatus?: (stage: string, detail: string) => void
    onPlan?: (planId: string, plan: EditPlan, assistantText: string) => void
    onFinalText?: (text: string) => void
    onError?: (message: string) => void
    onDone?: () => void
  },
): Promise<void> {
  const resp = await fetch(`${BASE}/sessions/${sid}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, asset_ids: assetIds }),
  })
  if (!resp.ok || !resp.body) {
    let msg = `HTTP ${resp.status}`
    try { msg = (await resp.json())?.detail?.msg || msg } catch { /* ignore */ }
    handlers.onError?.(msg)
    handlers.onDone?.()
    return
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      const raw = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      let event = 'message'
      let data = ''
      for (const line of raw.split('\n')) {
        if (line.startsWith('event: ')) event = line.slice(7).trim()
        else if (line.startsWith('data: ')) data += line.slice(6)
      }
      if (!data) continue
      let parsed: unknown
      try { parsed = JSON.parse(data) } catch { continue }
      if (!isRecord(parsed)) continue
      switch (event) {
        case 'token':
          if (typeof parsed.text === 'string') handlers.onToken?.(parsed.text)
          break
        case 'status':
          if (typeof parsed.stage === 'string' && typeof parsed.detail === 'string') {
            handlers.onStatus?.(parsed.stage, parsed.detail)
          }
          break
        case 'plan':
          if (typeof parsed.plan_id === 'string' && isRecord(parsed.plan)) {
            handlers.onPlan?.(parsed.plan_id, parsed.plan as unknown as EditPlan, String(parsed.assistant_text || ''))
          }
          break
        case 'final_text':
          if (typeof parsed.text === 'string') handlers.onFinalText?.(parsed.text)
          break
        case 'error':
          if (typeof parsed.message === 'string') handlers.onError?.(parsed.message)
          break
        case 'done': handlers.onDone?.(); break
      }
    }
  }
  handlers.onDone?.()
}
