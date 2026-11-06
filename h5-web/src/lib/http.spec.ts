/**
 * 共享请求层：超时、外部取消、401 重试、定时器清理。
 *
 * 原先 `request` 直接 `await fetch(...)`，既不设超时也不接受 signal：
 * 后端卡住时页面永远转圈，切页后旧请求还会覆盖新页面的状态。
 */

import { afterEach, describe, expect, it, vi } from 'vitest'
import { createHttpClient } from '@shared/http'

type ClientOptions = Parameters<typeof createHttpClient>[0]

function makeClient(overrides: Partial<ClientOptions> = {}) {
  return createHttpClient({
    base: '',
    getToken: () => '',
    refresh: async () => false,
    ...overrides,
  })
}

function fakeResponse(status: number, body: string) {
  return {
    status,
    ok: status >= 200 && status < 300,
    text: async () => body,
  } as unknown as Response
}

/** 永不 resolve 的 fetch，只在 signal abort 时 reject */
function hangingFetch() {
  return vi.fn(
    (_url: string, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          const err = new Error('aborted')
          err.name = 'AbortError'
          reject(err)
        })
      }),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('createHttpClient.request', () => {
  it('超时后抛出 TIMEOUT 并清理定时器', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', hangingFetch())
    const client = makeClient({ timeoutMs: 1000 })

    const pending = client.request('/slow')
    const assertion = expect(pending).rejects.toMatchObject({ code: 'TIMEOUT' })
    await vi.advanceTimersByTimeAsync(1000)
    await assertion

    expect(vi.getTimerCount()).toBe(0)
  })

  it('外部 signal 取消时抛出 ABORTED', async () => {
    vi.stubGlobal('fetch', hangingFetch())
    const client = makeClient()
    const controller = new AbortController()

    const pending = client.request('/x', { signal: controller.signal })
    const assertion = expect(pending).rejects.toMatchObject({ code: 'ABORTED' })
    controller.abort()
    await assertion
  })

  it('正常请求返回解析后的 JSON，且不残留定时器', async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(fakeResponse(200, '{"ok":true}')),
    )
    const client = makeClient({ timeoutMs: 5000 })

    const data = await client.request<{ ok: boolean }>('/ok')
    expect(data).toEqual({ ok: true })
    expect(vi.getTimerCount()).toBe(0)
  })

  it('401 后刷新令牌并重试一次', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(fakeResponse(401, '{"code":"UNAUTHORIZED"}'))
      .mockResolvedValueOnce(fakeResponse(200, '{"ok":true}'))
    vi.stubGlobal('fetch', fetchMock)
    const client = makeClient({ refresh: async () => true })

    const data = await client.request<{ ok: boolean }>('/protected')
    expect(data).toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('业务错误带出 code 与 message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        fakeResponse(422, '{"code":"VALIDATION_ERROR","message":"手机号格式不正确"}'),
      ),
    )
    const client = makeClient()

    await expect(client.request('/x')).rejects.toMatchObject({
      code: 'VALIDATION_ERROR',
      message: '手机号格式不正确',
      status: 422,
    })
  })
})
