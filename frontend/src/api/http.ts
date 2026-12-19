export interface Envelope<T> { code: number; msg?: string; data: T }

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message) }
}

export const AUTH_UNAUTHORIZED_EVENT = 'docpilot:auth-unauthorized'

export async function http<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { ...init, credentials: 'include' })
  if (response.status === 401) window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT))
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string; msg?: string }
    throw new ApiError(response.status, body.detail || body.msg || `HTTP ${response.status}`)
  }
  if (response.status === 204) return undefined as T
  const body = await response.json() as T | Envelope<T>
  return typeof body === 'object' && body !== null && 'code' in body
    ? (body as Envelope<T>).data : body as T
}
