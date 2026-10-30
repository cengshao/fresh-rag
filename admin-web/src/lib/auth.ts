/** 登录态与权限。轻量实现，避免为单页应用引入额外的状态库。 */

import { computed, reactive } from 'vue'
import { api, clearTokens, getRefreshToken, getToken, setTokens } from './api'

export interface RoleBrief {
  id: string
  code: string
  name: string
}

export interface CurrentUser {
  id: string
  username: string
  name: string
  phone: string
  email: string
  avatar: string
  is_superuser: boolean
  is_platform_admin: boolean
  must_change_password: boolean
  school_id: string | null
  school_name: string
  campus_id: string | null
  department_id: string | null
  role: RoleBrief | null
  permissions: string[]
  last_login_at: string | null
}

export interface LoginResult {
  access_token: string
  refresh_token: string
  must_change_password: boolean
  school_id: string | null
  school_name: string
  school_status: string
  is_platform_admin: boolean
  need_school_select: boolean
}

interface AuthState {
  user: CurrentUser | null
  loading: boolean
  loaded: boolean
}

export const auth = reactive<AuthState>({
  user: null,
  loading: false,
  loaded: false,
})

export const isLoggedIn = computed(() => Boolean(getToken()))
export const displayName = computed(() => auth.user?.name || auth.user?.username || '管理员')
export const roleName = computed(() => auth.user?.role?.name || (auth.user?.is_superuser ? '超级管理员' : '—'))

export function hasPerm(code: string | string[]): boolean {
  const perms = auth.user?.permissions || []
  if (perms.includes('*') || auth.user?.is_superuser) return true
  const list = Array.isArray(code) ? code : [code]
  return list.some((c) => perms.includes(c))
}

export async function login(
  username: string,
  password: string,
  remember = false,
): Promise<LoginResult> {
  const data = await api.post<LoginResult>('/admin/auth/login', { username, password, remember })
  setTokens(data.access_token, data.refresh_token)
  await loadMe(true)
  return data
}

export async function loadMe(force = false): Promise<CurrentUser | null> {
  if (!getToken()) {
    auth.loaded = true
    return null
  }
  if (auth.loaded && !force && auth.user) return auth.user
  auth.loading = true
  try {
    const me = await api.get<CurrentUser>('/admin/auth/me')
    auth.user = me
    auth.loaded = true
    return me
  } catch (err) {
    console.error('[auth] 获取当前用户失败', err)
    auth.user = null
    auth.loaded = true
    return null
  } finally {
    auth.loading = false
  }
}

export async function logout(): Promise<void> {
  try {
    // 必须把 refresh token 一并交给后端吊销，只清本地等于 refresh 仍可换新 access
    await api.post('/admin/auth/logout', { refresh_token: getRefreshToken() })
  } catch (err) {
    console.error('[auth] 退出登录接口异常', err)
  }
  clearTokens()
  // 退出时清掉租户与校区选择，避免下一个账号带着上一个账号的上下文
  localStorage.removeItem('fresh_admin_school')
  localStorage.removeItem('fresh_admin_campus')
  auth.user = null
  auth.loaded = false
}
