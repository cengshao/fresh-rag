/** 两端共用的请求基础设施：URL 组装、统一错误、401 单飞刷新、文件下载。 */

import { parseFieldErrors } from './errors'

export type Query = Record<string, string | number | boolean | null | undefined>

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
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.detail = detail
    this.requestId = requestId
    this.fieldErrors = fieldErrors
  }
}

export function buildUrl(base: string, path: string, query?: Query): string {
  const url = `${base}${path.startsWith('/') ? path : `/${path}`}`
  if (!query) return url
  const params = new URLSearchParams()
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') params.append(k, String(v))
  })
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE' | 'PATCH'
  body?: unknown
  query?: Query
  headers?: Record<string, string>
  retried?: boolean
  /** 外部取消信号（页面卸载、用户取消） */
  signal?: AbortSignal
  /** 单次请求超时（毫秒），不传用客户端默认值；0 表示不超时 */
  timeoutMs?: number
}

export interface HttpClientOptions {
  /** 接口前缀，如 `/api/v1` */
  base: string
  /** 当前 access token，空串表示未登录 */
  getToken: () => string
  /** 用 refresh token 换新令牌并落盘，返回是否成功 */
  refresh: () => Promise<boolean>
  /** 附加请求头（租户、追踪等） */
  headers?: () => Record<string, string>
  /** fetch 的 credentials，默认 same-origin */
  credentials?: RequestCredentials
  /** 这些前缀下的 401 属于业务错误（如密码错误），不触发续期 */
  authPathPrefixes?: string[]
  /** 刷新失败后的清理动作（清令牌、跳登录页） */
  onUnauthorized?: () => void
  /** 业务错误码的附加处理（如 SCHOOL_REQUIRED 跳转） */
  onErrorCode?: (code: string) => void
  /** 刷新结果的共享冷却时间，避免并发风暴 */
  refreshCooldownMs?: number
  /** 默认请求超时（毫秒），默认 15000；0 表示不超时 */
  timeoutMs?: number
  networkErrorMessage?: string
  timedOutMessage?: string
  unauthorizedMessage?: string
}

export interface HttpClient {
  request: <T>(path: string, options?: RequestOptions) => Promise<T>
  /** 单飞刷新：并发 401 只会真正刷新一次 */
  refresh: () => Promise<boolean>
  download: (path: string, query?: Query, filename?: string) => Promise<void>
  downloadUpload: (path: string, form: FormData, filename?: string) => Promise<void>
}

export function createHttpClient(options: HttpClientOptions): HttpClient {
  const {
    base,
    getToken,
    refresh: doRefresh,
    headers = () => ({}),
    credentials = 'same-origin',
    authPathPrefixes = [],
    onUnauthorized,
    onErrorCode,
    refreshCooldownMs = 500,
    timeoutMs: defaultTimeoutMs = 15000,
    networkErrorMessage = '网络连接失败，请检查网络后重试',
    timedOutMessage = '请求超时，请稍后重试',
    unauthorizedMessage = '登录已过期，请重新登录',
  } = options

  let refreshing: Promise<boolean> | null = null

  function refresh(): Promise<boolean> {
    if (!refreshing) {
      refreshing = doRefresh()
        .catch(() => false)
        .finally(() => {
          setTimeout(() => {
            refreshing = null
          }, refreshCooldownMs)
        })
    }
    return refreshing
  }

  function isAuthPath(path: string): boolean {
    return authPathPrefixes.some((prefix) => path.startsWith(prefix))
  }

  function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
    const token = getToken()
    return {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...headers(),
      ...extra,
    }
  }

  async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
    const {
      method = 'GET',
      body,
      query,
      headers: extraHeaders = {},
      retried = false,
      signal: externalSignal,
      timeoutMs = defaultTimeoutMs,
    } = opts
    const isForm = body instanceof FormData

    // 手写 AbortController：AbortSignal.any() 在 Node 18 不可用，
    // AbortSignal.timeout() 与 vitest fake timers 不兼容
    const controller = new AbortController()
    let timedOut = false
    const timer =
      timeoutMs > 0
        ? setTimeout(() => {
            timedOut = true
            controller.abort()
          }, timeoutMs)
        : undefined
    const onExternalAbort = (): void => controller.abort()
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort()
      else externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }

    const init: RequestInit = {
      method,
      credentials,
      signal: controller.signal,
      headers: {
        ...(isForm ? {} : { 'Content-Type': 'application/json' }),
        ...authHeaders(extraHeaders),
      },
    }
    if (body !== undefined && method !== 'GET') {
      init.body = isForm ? (body as FormData) : JSON.stringify(body)
    }

    try {
      let res: Response
      try {
        res = await fetch(buildUrl(base, path, query), init)
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') {
          throw timedOut
            ? new ApiError(timedOutMessage, 'TIMEOUT', 0, err)
            : new ApiError('请求已取消', 'ABORTED', 0, err)
        }
        console.error('[api] 网络请求失败', path, err)
        throw new ApiError(networkErrorMessage, 'NETWORK_ERROR', 0, err)
      }

      if (res.status === 401 && !retried && !isAuthPath(path)) {
        if (await refresh()) return request<T>(path, { ...opts, retried: true })
        onUnauthorized?.()
        throw new ApiError(unauthorizedMessage, 'UNAUTHORIZED', 401)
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
        onErrorCode?.(code)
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
    } finally {
      if (timer !== undefined) clearTimeout(timer)
      externalSignal?.removeEventListener('abort', onExternalAbort)
    }
  }

  async function saveBlob(blob: Blob, filename: string): Promise<void> {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  }

  /** 下载同样复用单飞刷新，避免令牌过期时用户只看到「下载失败」 */
  async function fetchDownload(doFetch: () => Promise<Response>): Promise<Response> {
    let res = await doFetch()
    if (res.status === 401 && (await refresh())) res = await doFetch()
    if (!res.ok) throw new ApiError('下载失败', 'DOWNLOAD_ERROR', res.status)
    return res
  }

  /** 下载单独放宽超时：导出报表、批量名单可能跑几十秒 */
  const DOWNLOAD_TIMEOUT_MS = 120000

  async function withDownloadTimeout<T>(fn: (signal: AbortSignal) => Promise<T>): Promise<T> {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), DOWNLOAD_TIMEOUT_MS)
    try {
      return await fn(controller.signal)
    } finally {
      clearTimeout(timer)
    }
  }

  async function download(path: string, query?: Query, filename = 'download.xlsx'): Promise<void> {
    const res = await withDownloadTimeout((signal) =>
      fetchDownload(() =>
        fetch(buildUrl(base, path, query), {
          credentials,
          headers: authHeaders(),
          signal,
        }),
      ),
    )
    await saveBlob(await res.blob(), filename)
  }

  async function downloadUpload(path: string, form: FormData, filename = 'download.csv'): Promise<void> {
    const res = await withDownloadTimeout((signal) =>
      fetchDownload(() =>
        fetch(buildUrl(base, path), {
          method: 'POST',
          credentials,
          body: form,
          headers: authHeaders(),
          signal,
        }),
      ),
    )
    await saveBlob(await res.blob(), filename)
  }

  return { request, refresh, download, downloadUpload }
}
