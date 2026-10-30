/** 学生端请求层。令牌存 localStorage，401 时跳转登录页。 */

export const API_BASE: string = import.meta.env.VITE_API_BASE || '/api/v1'
const TOKEN_KEY = 'fresh_student_token'
const REFRESH_KEY = 'fresh_student_refresh'

export class ApiError extends Error {
  code: string
  status: number
  constructor(message: string, code = 'ERROR', status = 0) {
    super(message)
    this.code = code
    this.status = status
  }
}

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setTokens(access: string, refresh?: string): void {
  localStorage.setItem(TOKEN_KEY, access)
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  else localStorage.removeItem(REFRESH_KEY)
}

export function clearTokens(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_KEY)
}

export function getRefreshToken(): string {
  return localStorage.getItem(REFRESH_KEY) || ''
}

type Query = Record<string, string | number | boolean | null | undefined>

function buildUrl(path: string, query?: Query): string {
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
  if (!query) return url
  const params = new URLSearchParams()
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') params.append(k, String(v))
  })
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

let refreshing: Promise<boolean> | null = null

async function tryRefresh(): Promise<boolean> {
  const refresh = localStorage.getItem(REFRESH_KEY) || ''
  if (!refresh) return false
  if (!refreshing) {
    refreshing = fetch(buildUrl('/student/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
      .then(async (res) => {
        if (!res.ok) return false
        const data = await res.json()
        setTokens(data.access_token, data.refresh_token)
        return true
      })
      .catch(() => false)
      .finally(() => {
        window.setTimeout(() => {
          refreshing = null
        }, 400)
      })
  }
  return refreshing
}

interface Options {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  query?: Query
  retried?: boolean
}

async function request<T>(path: string, options: Options = {}): Promise<T> {
  const { method = 'GET', body, query, retried = false } = options
  const token = getToken()
  const isForm = body instanceof FormData

  let res: Response
  try {
    res = await fetch(buildUrl(path, query), {
      method,
      headers: {
        ...(isForm ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined || method === 'GET' ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    })
  } catch (err) {
    console.error('[api] 网络异常', path, err)
    throw new ApiError('网络连接失败，请检查网络后重试', 'NETWORK_ERROR')
  }

  // 登录/刷新接口的 401 是「账号或密码错误」，不能当成令牌过期去续期和跳转，
  // 否则会把真实原因（学号不对/选错学校）掩盖成「登录已过期」。
  const isAuthPath = path.startsWith('/student/auth/login') || path.startsWith('/student/auth/refresh')

  if (res.status === 401 && !retried && !isAuthPath) {
    if (await tryRefresh()) return request<T>(path, { ...options, retried: true })
    clearTokens()
    if (!location.hash.includes('/login')) location.hash = '#/login'
    throw new ApiError('登录已过期，请重新登录', 'UNAUTHORIZED', 401)
  }

  const text = await res.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
  }
  if (!res.ok) {
    const obj = (payload || {}) as Record<string, unknown>
    throw new ApiError(
      typeof obj.message === 'string' ? obj.message : `请求失败（${res.status}）`,
      typeof obj.code === 'string' ? obj.code : 'HTTP_ERROR',
      res.status,
    )
  }
  return payload as T
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>(path, { query }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  del: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: 'POST', body: form }),
}

export interface Paged<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
}

/** SSE 流式问答：解析 event/data 帧。 */
export async function streamChat(
  body: { question: string; session_id?: string; campus_id?: string },
  handlers: {
    onMeta?: (data: Record<string, unknown>) => void
    onDelta?: (text: string) => void
    onDone?: (data: Record<string, unknown>) => void
    onError?: (message: string) => void
  },
  signal?: AbortSignal,
): Promise<void> {
  let res: Response
  try {
    res = await fetch(buildUrl('/student/chat/stream'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${getToken()}`,
      },
      body: JSON.stringify(body),
      signal,
    })
  } catch (err) {
    console.error('[chat] 连接失败', err)
    handlers.onError?.('连接失败，请检查网络')
    return
  }

  if (!res.ok || !res.body) {
    handlers.onError?.('问答服务暂时不可用，请稍后重试')
    return
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const handleFrame = (frame: string): void => {
    const lines = frame.split('\n')
    let event = 'message'
    const dataLines: string[] = []
    lines.forEach((line) => {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
    })
    if (!dataLines.length) return
    let payload: Record<string, unknown> = {}
    try {
      payload = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    if (event === 'meta') handlers.onMeta?.(payload)
    else if (event === 'delta') handlers.onDelta?.(String(payload.text || ''))
    else if (event === 'done') handlers.onDone?.(payload)
    else if (event === 'error') handlers.onError?.(String(payload.message || '生成失败'))
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() || ''
    frames.forEach((f) => f.trim() && handleFrame(f))
  }
  if (buffer.trim()) handleFrame(buffer)
}
