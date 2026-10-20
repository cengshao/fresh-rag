/** 学生登录态与全局轻提示。 */

import { computed, reactive } from 'vue'
import { api, clearTokens, getToken, setTokens } from './api'
import type { StudentMe } from './types'

interface State {
  me: StudentMe | null
  loading: boolean
  loaded: boolean
}

export const session = reactive<State>({ me: null, loading: false, loaded: false })

export const isLoggedIn = computed(() => Boolean(getToken()))
export const initials = computed(() => session.me?.name?.slice(-1) || '新')

export async function loginStudent(studentNo: string, password: string, consent: boolean): Promise<void> {
  const data = await api.post<{ access_token: string; refresh_token: string; must_change_password: boolean }>(
    '/student/auth/login',
    { student_no: studentNo, password, consent },
  )
  setTokens(data.access_token, data.refresh_token)
  await loadMe(true)
}

export async function loadMe(force = false): Promise<StudentMe | null> {
  if (!getToken()) {
    session.loaded = true
    return null
  }
  if (session.loaded && !force && session.me) return session.me
  session.loading = true
  try {
    session.me = await api.get<StudentMe>('/student/auth/me')
    session.loaded = true
    return session.me
  } catch (err) {
    console.error('[store] 获取个人信息失败', err)
    session.loaded = true
    return null
  } finally {
    session.loading = false
  }
}

export function logoutStudent(): void {
  clearTokens()
  session.me = null
  session.loaded = false
}

/* ---------------- Toast ---------------- */
export interface ToastItem {
  id: number
  title: string
  desc?: string
  tone: 'info' | 'success' | 'error'
}

export const toasts = reactive<ToastItem[]>([])
let seed = 0

export function pushToast(title: string, desc?: string, tone: ToastItem['tone'] = 'info'): void {
  const id = ++seed
  toasts.push({ id, title, desc, tone })
  window.setTimeout(() => {
    const idx = toasts.findIndex((t) => t.id === id)
    if (idx >= 0) toasts.splice(idx, 1)
  }, 2800)
}

export function reportError(err: unknown, fallback = '操作失败'): void {
  const msg = err instanceof Error ? err.message : fallback
  console.error('[h5]', err)
  pushToast(fallback, msg, 'error')
}
