/** 轻量全局提示。 */

import { reactive } from 'vue'

export type ToastTone = 'success' | 'error' | 'info'

export interface ToastItem {
  id: number
  tone: ToastTone
  title: string
  description?: string
}

export const toasts = reactive<ToastItem[]>([])

let seed = 0

function push(tone: ToastTone, title: string, description?: string): void {
  const id = ++seed
  toasts.push({ id, tone, title, description })
  window.setTimeout(() => dismiss(id), tone === 'error' ? 5200 : 3200)
}

export function dismiss(id: number): void {
  const idx = toasts.findIndex((t) => t.id === id)
  if (idx >= 0) toasts.splice(idx, 1)
}

export const toast = {
  success: (title: string, description?: string) => push('success', title, description),
  error: (title: string, description?: string) => push('error', title, description),
  info: (title: string, description?: string) => push('info', title, description),
}

export function reportError(err: unknown, fallback = '操作失败'): void {
  const message = err instanceof Error ? err.message : fallback
  console.error('[toast]', err)
  push('error', fallback, message)
}
