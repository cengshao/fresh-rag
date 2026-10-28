/** 轻量全局提示。 */

import { reactive } from 'vue'
import { ApiError } from './api'

export type ToastTone = 'success' | 'error' | 'info'

export interface ToastAction {
  label: string
  run: () => void
}

export interface ToastItem {
  id: number
  tone: ToastTone
  title: string
  description?: string
  action?: ToastAction
}

export const toasts = reactive<ToastItem[]>([])

let seed = 0

function push(
  tone: ToastTone,
  title: string,
  description?: string,
  action?: ToastAction,
): void {
  const id = ++seed
  toasts.push({ id, tone, title, description, action })
  window.setTimeout(() => dismiss(id), tone === 'error' ? 9000 : 3600)
}

export function dismiss(id: number): void {
  const idx = toasts.findIndex((t) => t.id === id)
  if (idx >= 0) toasts.splice(idx, 1)
}

export const toast = {
  success: (title: string, description?: string, action?: ToastAction) =>
    push('success', title, description, action),
  error: (title: string, description?: string, action?: ToastAction) =>
    push('error', title, description, action),
  info: (title: string, description?: string, action?: ToastAction) =>
    push('info', title, description, action),
}

function describeError(err: unknown, fallback: string): string {
  const message = err instanceof Error ? err.message : fallback
  if (!(err instanceof ApiError)) return message

  const fields = Object.keys(err.fieldErrors)
  if (fields.length) {
    return `${message}（${fields.length} 项需要修改，已在表单中标红）`
  }
  if (err.status >= 500 || err.status === 0 || err.code === 'INTERNAL_ERROR') {
    return err.requestId ? `${message} · 请求编号 ${err.requestId}` : message
  }
  return message
}

export function reportError(err: unknown, fallback = '操作失败'): void {
  console.error('[toast]', err)
  push('error', fallback, describeError(err, fallback))
}
