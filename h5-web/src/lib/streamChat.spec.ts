import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { streamChat } from './api'

function memoryStorage(): Storage {
  const data = new Map<string, string>()
  return {
    get length() {
      return data.size
    },
    clear: () => data.clear(),
    getItem: (key: string) => data.get(key) ?? null,
    key: (index: number) => Array.from(data.keys())[index] ?? null,
    removeItem: (key: string) => data.delete(key),
    setItem: (key: string, value: string) => data.set(key, value),
  }
}

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)))
      controller.close()
    },
  })
  return { ok: true, status: 200, body } as unknown as Response
}

describe('streamChat', () => {
  beforeEach(() => {
    const storage = memoryStorage()
    storage.setItem('fresh_student_token', 'test-token')
    vi.stubGlobal('localStorage', storage)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('跨 chunk 分帧后仍能还原 meta/delta/done', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        sseResponse([
          'event: meta\ndata: {"sess',
          'ion_id":"s1"}\n\nevent: delta\ndata: {"text":"你',
          '好"}\n\nevent: done\ndata: {"ok":true}\n\n',
        ]),
      ),
    )

    const meta = vi.fn()
    const delta = vi.fn()
    const done = vi.fn()

    await streamChat({ question: '报到时间' }, { onMeta: meta, onDelta: delta, onDone: done })

    expect(meta).toHaveBeenCalledWith({ session_id: 's1' })
    expect(delta).toHaveBeenCalledWith('你好')
    expect(done).toHaveBeenCalledWith({ ok: true })
  })

  it('error 事件转成 onError 文案', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(sseResponse(['event: error\ndata: {"message":"生成失败，请稍后重试"}\n\n'])),
    )

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(onError).toHaveBeenCalledWith('生成失败，请稍后重试')
  })

  it('非 2xx 服务异常回退到通用提示，不尝试解析 body', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 503, body: null } as unknown as Response),
    )

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(onError).toHaveBeenCalledWith('问答服务暂时不可用，请稍后重试')
  })

  it('429 按 Retry-After 提示操作频繁，而不是笼统的"服务不可用"', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 429,
        body: null,
        headers: { get: (k: string) => (k === 'Retry-After' ? '12' : null) },
      } as unknown as Response),
    )

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(onError).toHaveBeenCalledWith('提问太频繁，请 12 秒后再试')
  })

  it('429 无 Retry-After 时回退到默认 60 秒', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 429,
        body: null,
        headers: { get: () => null },
      } as unknown as Response),
    )

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(onError).toHaveBeenCalledWith('提问太频繁，请 60 秒后再试')
  })

  it('会话失效（404）时清掉本地 session_id 并不带它重试一次', async () => {
    const storage = memoryStorage()
    storage.setItem('fresh_student_token', 'test-token')
    storage.setItem('fresh_chat_session', 'dead-session')
    vi.stubGlobal('localStorage', storage)

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 404, body: null } as unknown as Response)
      .mockResolvedValueOnce(sseResponse(['event: done\ndata: {"ok":true}\n\n']))
    vi.stubGlobal('fetch', fetchMock)

    const done = vi.fn()
    const onError = vi.fn()
    await streamChat(
      { question: 'x', session_id: 'dead-session' },
      { onDone: done, onError },
    )

    expect(fetchMock).toHaveBeenCalledTimes(2)
    const retryBody = JSON.parse((fetchMock.mock.calls[1][1] as RequestInit).body as string)
    expect(retryBody.session_id).toBeUndefined()
    expect(storage.getItem('fresh_chat_session')).toBeNull()
    expect(done).toHaveBeenCalledWith({ ok: true })
    expect(onError).not.toHaveBeenCalled()
  })

  it('重试仍 404 时提示会话失效', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: false, status: 404, body: null } as unknown as Response)
    vi.stubGlobal('fetch', fetchMock)

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(onError).toHaveBeenCalledWith('会话已失效，请重新开始提问')
  })
})
