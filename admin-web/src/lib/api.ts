/**
 * 统一请求层：携带令牌、规范化错误、处理 401 跳转。
 */

import { parseFieldErrors } from '@shared/errors'

export const API_BASE: string = import.meta.env.VITE_API_BASE || '/api/v1'
const TOKEN_KEY = 'fresh_admin_token'
const REFRESH_KEY = 'fresh_admin_refresh'
// 开启后 access token 只放内存，刷新页面靠 HttpOnly refresh Cookie 恢复
const COOKIE_MODE = import.meta.env.VITE_AUTH_COOKIE_MODE === '1'
let memoryAccess = ''

export interface FieldError {
  field: string
  msg: string
}

export class ApiError extends Error {
  code: string
  status: number
  detail: unknown
  requestId: string
  fieldErrors: Record<string, string>

  constructor(
    message: string,
    code = 'ERROR',
    status = 0,
    detail: unknown = null,
    requestId = '',
    fieldErrors: Record<string, string> = {},
  ) {
    super(message)
    this.code = code
    this.status = status
    this.detail = detail
    this.requestId = requestId
    this.fieldErrors = fieldErrors
  }
}

export { parseFieldErrors }

export function getToken(): string {
  return memoryAccess || localStorage.getItem(TOKEN_KEY) || ''
}

export function setTokens(access: string, refresh?: string): void {
  if (COOKIE_MODE) {
    memoryAccess = access
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
    return
  }
  localStorage.setItem(TOKEN_KEY, access)
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  else localStorage.removeItem(REFRESH_KEY)
}

export function clearTokens(): void {
  memoryAccess = ''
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

/**
 * 当前学校提供者：由 lib/school.ts 注册，避免 api ⇄ school 循环依赖。
 * 平台超管切换学校后，所有请求自动带上 X-School-Id。
 */
let schoolProvider: () => string = () => ''
let platformProvider: () => boolean = () => false

export function setSchoolContext(provider: () => string, isPlatform: () => boolean): void {
  schoolProvider = provider
  platformProvider = isPlatform
}

function tenantHeaders(): Record<string, string> {
  const schoolId = schoolProvider()
  return schoolId ? { 'X-School-Id': schoolId } : {}
}

export function isPlatformAdmin(): boolean {
  return platformProvider()
}

let refreshing: Promise<boolean> | null = null

async function tryRefresh(): Promise<boolean> {
  const refresh = getRefreshToken()
  // Cookie 模式下 refresh token 不在 localStorage，仍要尝试一次
  if (!refreshing) {
    refreshing = fetch(buildUrl('/admin/auth/refresh'), {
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
        }, 500)
      })
  }
  return refreshing
}

/** 页面刷新后恢复会话：Cookie 模式没有本地 access token，需要先静默刷新。 */
export async function restoreSession(): Promise<boolean> {
  if (getToken()) return true
  return tryRefresh()
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE' | 'PATCH'
  body?: unknown
  query?: Query
  headers?: Record<string, string>
  raw?: boolean
  retried?: boolean
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query, headers = {}, retried = false } = options
  const token = getToken()
  const isForm = body instanceof FormData

  const init: RequestInit = {
    method,
    headers: {
      ...(isForm ? {} : { 'Content-Type': 'application/json' }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...tenantHeaders(),
      ...headers,
    },
  }
  if (body !== undefined && method !== 'GET') {
    init.body = isForm ? (body as FormData) : JSON.stringify(body)
  }

  let res: Response
  let failure: unknown = null
  try {
    res = await fetch(buildUrl(path, query), init)
  } catch (err) {
    failure = err
    console.error('[api] 网络请求失败', path, err)
    throw new ApiError('网络连接异常，请检查网络后重试；若持续失败请联系管理员', 'NETWORK_ERROR', 0, err)
  }

  // 登录接口的 401 是「账号或密码错误」，不要当成令牌过期处理
  const isAuthPath = path.startsWith('/admin/auth/login') || path.startsWith('/admin/auth/refresh')

  if (res.status === 401 && !retried && !isAuthPath) {
    const ok = await tryRefresh()
    if (ok) return request<T>(path, { ...options, retried: true })
    clearTokens()
    if (!location.hash.includes('/login')) {
      location.hash = '#/login'
    }
    throw new ApiError('登录状态已过期，请重新登录', 'UNAUTHORIZED', 401, failure)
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
    const code = typeof obj.code === 'string' ? obj.code : 'HTTP_ERROR'
    // 平台超管尚未选择学校：跳回平台总览引导选择
    if (code === 'SCHOOL_REQUIRED' && !location.hash.includes('/platform')) {
      location.hash = '#/platform'
    }
    throw new ApiError(
      typeof obj.message === 'string' ? obj.message : `请求失败（${res.status}）`,
      code,
      res.status,
      obj.detail ?? null,
      typeof obj.request_id === 'string' ? obj.request_id : '',
      parseFieldErrors(obj.detail),
    )
  }
  return payload as T
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>(path, { query }),
  post: <T>(path: string, body?: unknown, query?: Query) => request<T>(path, { method: 'POST', body, query }),
  put: <T>(path: string, body?: unknown, query?: Query) => request<T>(path, { method: 'PUT', body, query }),
  del: <T>(path: string, query?: Query) => request<T>(path, { method: 'DELETE', query }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: 'POST', body: form }),
  async downloadUpload(path: string, form: FormData, filename = 'download.csv'): Promise<void> {
    const doFetch = (): Promise<Response> => {
      const token = getToken()
      return fetch(buildUrl(path), {
        method: 'POST',
        body: form,
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...tenantHeaders(),
        },
      })
    }
    let res = await doFetch()
    if (res.status === 401 && (await tryRefresh())) res = await doFetch()
    if (!res.ok) throw new ApiError('下载失败', 'DOWNLOAD_ERROR', res.status)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  },
  async download(path: string, query?: Query, filename = 'download.xlsx'): Promise<void> {
    const doFetch = (): Promise<Response> => {
      const token = getToken()
      return fetch(buildUrl(path, query), {
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...tenantHeaders(),
        },
      })
    }
    let res = await doFetch()
    // 导出也走单飞刷新：否则令牌过期时用户只看到「下载失败」
    if (res.status === 401 && (await tryRefresh())) {
      res = await doFetch()
    }
    if (!res.ok) throw new ApiError('下载失败', 'DOWNLOAD_ERROR', res.status)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  },
}

export interface Paged<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
}

export function mediaUrl(path: string): string {
  if (!path) return ''
  if (path.startsWith('http')) return path
  return path
}
