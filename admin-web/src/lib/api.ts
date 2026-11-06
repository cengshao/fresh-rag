/**
 * 管理端请求层：共享客户端（@shared/http）负责 URL、错误、401 刷新与下载，
 * 这里只注入令牌存储、租户头与平台跳转。
 */

import { ApiError, buildUrl, createHttpClient } from '@shared/http'

export { ApiError }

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

export function isPlatformAdmin(): boolean {
  return platformProvider()
}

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

/** Cookie 模式下 refresh token 不在 localStorage，仍要尝试一次 */
async function refreshTokens(): Promise<boolean> {
  try {
    const res = await fetch(buildUrl(API_BASE, '/admin/auth/refresh'), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: getRefreshToken() }),
    })
    if (!res.ok) return false
    const data = await res.json()
    setTokens(data.access_token, data.refresh_token)
    return true
  } catch {
    return false
  }
}

function toLogin(): void {
  clearTokens()
  if (!location.hash.includes('/login')) location.hash = '#/login'
}

const client = createHttpClient({
  base: API_BASE,
  getToken,
  refresh: refreshTokens,
  headers: (): Record<string, string> => {
    const schoolId = schoolProvider()
    return schoolId ? { 'X-School-Id': schoolId } : {}
  },
  credentials: 'include',
  authPathPrefixes: ['/admin/auth/login', '/admin/auth/refresh'],
  onUnauthorized: toLogin,
  onErrorCode: (code) => {
    // 平台超管尚未选择学校：跳回平台总览引导选择
    if (code === 'SCHOOL_REQUIRED' && !location.hash.includes('/platform')) {
      location.hash = '#/platform'
    }
  },
  networkErrorMessage: '网络连接异常，请检查网络后重试；若持续失败请联系管理员',
  unauthorizedMessage: '登录状态已过期，请重新登录',
})

/** 页面刷新后恢复会话：Cookie 模式没有本地 access token，需要先静默刷新。 */
export async function restoreSession(): Promise<boolean> {
  if (getToken()) return true
  return client.refresh()
}

/** 可选透传：页面需要取消/放宽超时时用（如大列表、导出） */
interface CallOpts {
  signal?: AbortSignal
  timeoutMs?: number
}

export const api = {
  get: <T>(
    path: string,
    query?: Record<string, string | number | boolean | null | undefined>,
    opts?: CallOpts,
  ) => client.request<T>(path, { query, ...opts }),
  post: <T>(
    path: string,
    body?: unknown,
    query?: Record<string, string | number | boolean | null | undefined>,
    opts?: CallOpts,
  ) => client.request<T>(path, { method: 'POST', body, query, ...opts }),
  put: <T>(
    path: string,
    body?: unknown,
    query?: Record<string, string | number | boolean | null | undefined>,
    opts?: CallOpts,
  ) => client.request<T>(path, { method: 'PUT', body, query, ...opts }),
  del: <T>(
    path: string,
    query?: Record<string, string | number | boolean | null | undefined>,
    opts?: CallOpts,
  ) => client.request<T>(path, { method: 'DELETE', query, ...opts }),
  upload: <T>(path: string, form: FormData, opts?: CallOpts) =>
    client.request<T>(path, { method: 'POST', body: form, ...opts }),
  downloadUpload: (path: string, form: FormData, filename = 'download.csv') =>
    client.downloadUpload(path, form, filename),
  download: (
    path: string,
    query?: Record<string, string | number | boolean | null | undefined>,
    filename = 'download.xlsx',
  ) => client.download(path, query, filename),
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
