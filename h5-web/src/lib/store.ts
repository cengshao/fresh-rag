/** 学生登录态与全局轻提示。 */

import { computed, reactive } from 'vue'
import { api, clearTokens, getRefreshToken, getToken, setTokens } from './api'
import { applyTheme } from './theme'
import type { StudentMe } from './types'

interface State {
  me: StudentMe | null
  loading: boolean
  loaded: boolean
}

export const session = reactive<State>({ me: null, loading: false, loaded: false })

export const isLoggedIn = computed(() => Boolean(getToken()))
export const initials = computed(() => session.me?.name?.slice(-1) || '新')

const LAST_SCHOOL_KEY = 'fresh_student_school'

export interface SchoolBrief {
  id: string
  name: string
  short_name: string
  code: string
  logo_url: string
  theme_color: string
  status: string
  campus_count: number
}

/** 记住上次选择的学校，下次打开登录页自动回填。 */
export function lastSchoolId(): string {
  return localStorage.getItem(LAST_SCHOOL_KEY) || ''
}

export function rememberSchool(id: string): void {
  localStorage.setItem(LAST_SCHOOL_KEY, id)
}

export async function fetchSchools(keyword = ''): Promise<SchoolBrief[]> {
  return api.get<SchoolBrief[]>('/public/schools', { q: keyword })
}

export async function loginStudent(
  schoolId: string,
  studentNo: string,
  password: string,
  consentVersion: string,
): Promise<{ mustChangePassword: boolean }> {
  const data = await api.post<{ access_token: string; refresh_token: string; must_change_password: boolean }>(
    '/student/auth/login',
    {
      school_id: schoolId,
      student_no: studentNo,
      password,
      consent: true,
      consent_version: consentVersion,
    },
  )
  setTokens(data.access_token, data.refresh_token)
  rememberSchool(schoolId)
  await loadMe(true)
  return { mustChangePassword: Boolean(data.must_change_password) }
}

/** 名单激活：认领账号并设置自己的密码，成功后直接进入登录态。 */
export async function activateStudent(input: {
  schoolId: string
  studentNo: string
  name: string
  idCardLast6: string
  password: string
  consentVersion: string
}): Promise<void> {
  const data = await api.post<{ access_token: string; refresh_token: string }>(
    '/student/auth/activate',
    {
      school_id: input.schoolId,
      student_no: input.studentNo.trim(),
      name: input.name.trim(),
      id_card_last6: input.idCardLast6.trim().toUpperCase(),
      password: input.password,
      consent: true,
      consent_version: input.consentVersion,
    },
  )
  setTokens(data.access_token, data.refresh_token)
  rememberSchool(input.schoolId)
  await loadMe(true)
}

export interface ConsentDoc {
  version: string
  title: string
  updated_at: string
  content: string
}

export async function fetchConsent(schoolId?: string): Promise<ConsentDoc> {
  return api.get<ConsentDoc>('/public/consent', { school_id: schoolId })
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
    // 全站色板跟随学校主题色（含刷新后的首屏）
    applyTheme(session.me.school?.theme_color)
    return session.me
  } catch (err) {
    console.error('[store] 获取个人信息失败', err)
    session.loaded = true
    return null
  } finally {
    session.loading = false
  }
}

/** 只清理本地登录态；改密后旧令牌已因 pv 变化失效，不需要再调 logout。 */
export function clearStudentSession(): void {
  clearTokens()
  session.me = null
  session.loaded = false
}

/** 主动退出：先把 refresh token 交给后端吊销，再清本地。 */
export async function logoutStudent(): Promise<void> {
  try {
    await api.post('/student/auth/logout', { refresh_token: getRefreshToken() })
  } catch (err) {
    // 令牌已失效时 logout 会 401；本地仍必须清理，避免卡在已登录界面
    console.error('[store] 退出登录接口异常', err)
  } finally {
    clearStudentSession()
  }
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
