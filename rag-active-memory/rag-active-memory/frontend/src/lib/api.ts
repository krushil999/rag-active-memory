import type {
  ChatResponse,
  Conversation,
  ConversationDetail,
  DashboardStats,
  DocumentItem,
  MemoryCategory,
  MemoryItem,
  Page,
  RuntimeSettings,
  SettingsView,
} from './types'

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''
const USER_KEY = 'rag-user-id'

/**
 * Local profile id. This separates data between local profiles but is NOT authentication.
 * The backend is local-development-only (see README).
 */
export function getUserId(): string {
  let id: string | null = null
  try {
    id = localStorage.getItem(USER_KEY)
  } catch {
    /* storage unavailable */
  }
  if (!id) {
    id = 'user-' + crypto.randomUUID().replace(/-/g, '').slice(0, 20)
    try {
      localStorage.setItem(USER_KEY, id)
    } catch {
      /* ignore */
    }
  }
  return id
}

export function setUserId(id: string) {
  localStorage.setItem(USER_KEY, id)
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`
  try {
    const body = await res.json()
    message = body?.error?.message ?? body?.detail ?? message
  } catch {
    /* not JSON */
  }
  if (res.status === 502 && message.includes('quota')) {
    message += ' Your Gemini free-tier quota may be used up; try another model on the Settings page or wait.'
  }
  return new ApiError(res.status, message)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        'X-User-Id': getUserId(),
        ...(init.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
      },
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the backend. Is it running on http://127.0.0.1:8000?')
  }
  if (!res.ok) throw await parseError(res)
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

const json = (body: unknown) => JSON.stringify(body)
const qs = (params: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') s.set(k, String(v))
  })
  const str = s.toString()
  return str ? `?${str}` : ''
}

export const api = {
  health: () => request<{ status: string; llm_configured: boolean; memory_provider: string }>('/api/health'),
  stats: () => request<DashboardStats>('/api/dashboard/stats'),
  diagnostics: () => request<Record<string, unknown>>('/api/diagnostics'),

  // Conversations
  listConversations: (q?: string, page = 1) =>
    request<Page<Conversation>>(`/api/conversations${qs({ q, page, page_size: 50 })}`),
  createConversation: (title?: string) =>
    request<Conversation>('/api/conversations', { method: 'POST', body: json({ title }) }),
  getConversation: (id: string) => request<ConversationDetail>(`/api/conversations/${id}`),
  renameConversation: (id: string, title: string) =>
    request<Conversation>(`/api/conversations/${id}`, { method: 'PATCH', body: json({ title }) }),
  deleteConversation: (id: string) => request<void>(`/api/conversations/${id}`, { method: 'DELETE' }),

  // Chat
  chat: (body: { message: string; conversation_id?: string; document_ids?: string[]; regenerate?: boolean }) =>
    request<ChatResponse>('/api/chat', { method: 'POST', body: json(body) }),

  // Documents
  listDocuments: (params: { q?: string; status?: string; content_type?: string; page?: number; page_size?: number }) =>
    request<Page<DocumentItem>>(`/api/documents${qs(params)}`),
  getDocument: (id: string) => request<DocumentItem>(`/api/documents/${id}`),
  deleteDocument: (id: string) => request<void>(`/api/documents/${id}`, { method: 'DELETE' }),
  reindexDocument: (id: string) => request<DocumentItem>(`/api/documents/${id}/reindex`, { method: 'POST' }),
  uploadDocument: (file: File, onProgress: (pct: number) => void) =>
    new Promise<DocumentItem>((resolve, reject) => {
      // XMLHttpRequest is used here because fetch() cannot report upload progress.
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${BASE}/api/documents/upload`)
      xhr.setRequestHeader('X-User-Id', getUserId())
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100))
      xhr.onload = () => {
        let body: { error?: { message?: string } } & DocumentItem
        try {
          body = JSON.parse(xhr.responseText)
        } catch {
          return reject(new ApiError(xhr.status, `Upload failed (${xhr.status})`))
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(body)
        else reject(new ApiError(xhr.status, body?.error?.message ?? `Upload failed (${xhr.status})`))
      }
      xhr.onerror = () => reject(new ApiError(0, 'Cannot reach the backend.'))
      const form = new FormData()
      form.append('file', file)
      xhr.send(form)
    }),

  // Memories
  listMemories: (params: { q?: string; category?: string; page?: number }) =>
    request<Page<MemoryItem>>(`/api/memories${qs({ ...params, page_size: 50 })}`),
  createMemory: (content: string, category: MemoryCategory) =>
    request<MemoryItem>('/api/memories', { method: 'POST', body: json({ content, category }) }),
  updateMemory: (id: string, patch: { content?: string; category?: MemoryCategory }) =>
    request<MemoryItem>(`/api/memories/${encodeURIComponent(id)}`, { method: 'PATCH', body: json(patch) }),
  deleteMemory: (id: string) => request<void>(`/api/memories/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  clearMemories: () => request<{ deleted: number }>('/api/memories?confirm=true', { method: 'DELETE' }),

  // Settings
  getSettings: () => request<SettingsView>('/api/settings'),
  updateSettings: (patch: Partial<RuntimeSettings>) =>
    request<SettingsView>('/api/settings', { method: 'PATCH', body: json(patch) }),
}
