/** 学生端请求层。令牌存 localStorage，401 时由共享客户端触发续期并回登录页。 */

import { buildUrl, createHttpClient, ApiError } from '@shared/http'

export { ApiError }

export const API_BASE: string = import.meta.env.VITE_API_BASE || '/api/v1'
const TOKEN_KEY = 'fresh_student_token'
const REFRESH_KEY = 'fresh_student_refresh'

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

async function refreshTokens(): Promise<boolean> {
  const refresh = getRefreshToken()
  if (!refresh) return false
  try {
    const res = await fetch(buildUrl(API_BASE, '/student/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
    if (!res.ok) return false
    const data = await res.json()
    setTokens(data.access_token, data.refresh_token)
    return true
  } catch {
    return false
  }
}

const client = createHttpClient({
  base: API_BASE,
  getToken,
  refresh: refreshTokens,
  authPathPrefixes: ['/student/auth/login', '/student/auth/refresh'],
  onUnauthorized: () => {
    clearTokens()
    if (!location.hash.includes('/login')) location.hash = '#/login'
  },
  refreshCooldownMs: 400,
  networkErrorMessage: '网络连接失败，请检查网络后重试',
  unauthorizedMessage: '登录已过期，请重新登录',
})

type Query = Record<string, string | number | boolean | null | undefined>

/** 可选透传：页面卸载时要取消在途请求 */
interface CallOpts {
  signal?: AbortSignal
  timeoutMs?: number
}

export const api = {
  get: <T>(path: string, query?: Query, opts?: CallOpts) =>
    client.request<T>(path, { query, ...opts }),
  post: <T>(path: string, body?: unknown, opts?: CallOpts) =>
    client.request<T>(path, { method: 'POST', body, ...opts }),
  put: <T>(path: string, body?: unknown, opts?: CallOpts) =>
    client.request<T>(path, { method: 'PUT', body, ...opts }),
  del: <T>(path: string, opts?: CallOpts) =>
    client.request<T>(path, { method: 'DELETE', ...opts }),
  upload: <T>(path: string, form: FormData, opts?: CallOpts) =>
    client.request<T>(path, { method: 'POST', body: form, ...opts }),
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
  // 会话 id 可能被用户删除或在别的账号下残留；重试时按需丢弃，避免一直 404
  let effectiveBody = body
  const doFetch = (): Promise<Response> =>
    fetch(buildUrl(API_BASE, '/student/chat/stream'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${getToken()}`,
      },
      body: JSON.stringify(effectiveBody),
      signal,
    })

  try {
    res = await doFetch()
    // 流式接口也必须复用统一的续期逻辑，否则令牌过期后问答会一直失败
    if (res.status === 401) {
      if (!(await client.refresh())) {
        clearTokens()
        if (!location.hash.includes('/login')) location.hash = '#/login'
        handlers.onError?.('登录已过期，请重新登录')
        return
      }
      res = await doFetch()
    }
    // 会话失效（删过会话/换账号）：清掉本地残留 id，不带 session_id 重试一次
    if (res.status === 404 && effectiveBody.session_id) {
      localStorage.removeItem('fresh_chat_session')
      effectiveBody = { ...effectiveBody }
      delete effectiveBody.session_id
      res = await doFetch()
    }
  } catch (err) {
    console.error('[chat] 连接失败', err)
    handlers.onError?.('连接失败，请检查网络')
    return
  }

  if (res.status === 429) {
    const retryAfter = Number(res.headers?.get?.('Retry-After'))
    const seconds = Number.isFinite(retryAfter) && retryAfter > 0 ? Math.ceil(retryAfter) : 60
    handlers.onError?.(`提问太频繁，请 ${seconds} 秒后再试`)
    return
  }
  if (res.status === 404) {
    handlers.onError?.('会话已失效，请重新开始提问')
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
