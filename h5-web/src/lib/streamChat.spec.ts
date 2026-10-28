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

  it('非 2xx 响应直接回调错误，不尝试解析 body', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 503, body: null } as unknown as Response),
    )

    const onError = vi.fn()
    await streamChat({ question: 'x' }, { onError })

    expect(onError).toHaveBeenCalledWith('问答服务暂时不可用，请稍后重试')
  })
})
