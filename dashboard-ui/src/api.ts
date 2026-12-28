let token = ''
let active = false

export function setSession(value: string) { token = value; active = Boolean(value) }
export function setLoginToken(value: string) { token = value; active = false }

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('X-Admin-Token', token)
  if (options.body) headers.set('Content-Type', 'application/json')
  const response = await fetch(path.startsWith('/') ? path : '/api/dashboard/' + path,
    { ...options, headers, cache: 'no-store' })
  if (response.status === 403 && active) window.dispatchEvent(new Event('dashboard-session-expired'))
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : '요청을 처리하지 못했습니다.')
  }
  return (response.headers.get('content-type') || '').includes('application/json')
    ? await response.json() as T : await response.blob() as T
}

export function post<T>(path: string, body: unknown) {
  return request<T>(path, { method: 'POST', body: JSON.stringify(body) })
}
export const query = (values: Record<string, string | number | null | undefined>) => {
  const params = new URLSearchParams()
  Object.entries(values).forEach(([k, v]) => { if (v != null) params.set(k, String(v)) })
  return '?' + params.toString()
}
export const number = (n: number | null | undefined) => (n ?? 0).toLocaleString('ko-KR')
export function dateTime(value?: string | null) {
  if (!value) return '기록 없음'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })
}
export interface Summary {
  date: string; messages_total: number; messages_today: number; active_users_today: number
  users_total: number; chats_total: number; pending_mentions: number; retention_days: number
}
export interface User { user_id: string; display_name: string | null; alias: string; last_seen: string }
export interface UserDetail {
  user: { display_name: string | null; first_seen: string; last_seen: string }
  nicknames: { old_name: string; new_name: string; changed_at: string }[]
  membership: { chat_name: string | null; event_type: string; occurred_at: string }[]
  warnings: { created_at: string; active: boolean; reason: string; cancelled_reason: string }[]
}
export interface Progress {
  total: number; chat_total: number; level: number; xp: number; need: number
  ranks: [number | null, number][]; days: Record<string, number>; today: string
}
export interface Edits {
  alias: string; memo: string
  audit: { field: string; before_value: string; after_value: string; reason: string; created_at: string }[]
}
export interface Message {
  id: string; chat_id: string; is_main: boolean; message_type: string
  message_text: string | null; created_at: string; unsent_at: string | null; media_status: string | null
}
export interface Activity { configured: boolean; days: { date: string; messages: number; users: number }[] }
export interface Keywords {
  title: string; subtitle: string; items: [string, number][]
  rising: [string, number | null, number][]; index_pending?: boolean
}
export interface KeywordSettings { excluded: string[]; dictionary: string[]; kiwi: boolean }
