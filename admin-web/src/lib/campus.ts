/** 校区上下文：全局共享，管理员切换后所有配置页跟随。 */

import { computed, reactive } from 'vue'
import { api } from './api'
import type { Campus } from './types'

const STORAGE_KEY = 'fresh_admin_campus'

interface CampusState {
  items: Campus[]
  currentId: string
  loaded: boolean
}

export const campusState = reactive<CampusState>({
  items: [],
  currentId: localStorage.getItem(STORAGE_KEY) || '',
  loaded: false,
})

export const currentCampus = computed<Campus | null>(
  () => campusState.items.find((c) => c.id === campusState.currentId) || campusState.items[0] || null,
)

export const hasCampus = computed(() => Boolean(currentCampus.value?.id))

export function setCampus(id: string): void {
  campusState.currentId = id
  localStorage.setItem(STORAGE_KEY, id)
}

/** 切换学校后清空校区缓存，避免带着上一所学校的校区发请求。 */
export function resetCampus(): void {
  campusState.items = []
  campusState.currentId = ''
  campusState.loaded = false
  localStorage.removeItem(STORAGE_KEY)
}

export async function loadCampuses(force = false): Promise<Campus[]> {
  if (campusState.loaded && !force) return campusState.items
  try {
    const items = await api.get<Campus[]>('/admin/school/campuses/all')
    campusState.items = items
    campusState.loaded = true
    const valid = items.some((c) => c.id === campusState.currentId)
    if (!valid && items.length) {
      setCampus((items.find((c) => c.is_main) || items[0]).id)
    }
  } catch (err) {
    console.error('[campus] 加载校区失败', err)
    campusState.items = []
  }
  return campusState.items
}
