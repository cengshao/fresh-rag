/**
 * 学校（租户）上下文。
 *
 * 平台超管可在顶部切换学校，切换后所有请求自动携带 X-School-Id；
 * 学校管理员只有本校，上下文固定。
 */

import { computed, reactive, watch } from 'vue'
import { api, setSchoolContext } from './api'
import { auth, hasPerm } from './auth'
import { loadCampuses, resetCampus } from './campus'

const STORAGE_KEY = 'fresh_admin_school'

export interface SchoolOption {
  id: string
  name: string
  short_name: string
  code: string
  logo_url?: string
  theme_color?: string
  status: string
  report_start?: string | null
  report_end?: string | null
  hotline?: string
  campus_count?: number
  student_count?: number
  department_count?: number
  document_count?: number
  flow_status?: string
  last_active_at?: string
}

interface SchoolState {
  items: SchoolOption[]
  currentId: string
  loaded: boolean
}

export const schoolState = reactive<SchoolState>({
  items: [],
  currentId: localStorage.getItem(STORAGE_KEY) || '',
  loaded: false,
})

export const isPlatformAdmin = computed(() => Boolean(auth.user?.is_platform_admin))

export const currentSchool = computed<SchoolOption | null>(() => {
  if (!isPlatformAdmin.value) {
    const own = auth.user?.school_id
    if (!own) return null
    return (
      schoolState.items.find((s) => s.id === own) || {
        id: own,
        name: auth.user?.school_name || '本校',
        short_name: auth.user?.school_name || '本校',
        code: '',
        status: 'active',
      }
    )
  }
  return schoolState.items.find((s) => s.id === schoolState.currentId) || null
})

export const hasSchool = computed(() => Boolean(currentSchool.value?.id))

// 注册到请求层，避免循环依赖
setSchoolContext(
  () => currentSchool.value?.id || '',
  () => isPlatformAdmin.value,
)

export function setSchool(id: string): void {
  schoolState.currentId = id
  localStorage.setItem(STORAGE_KEY, id)
  resetCampus()
}

/**
 * 切换学校后自动重新加载该校校区。
 * 平台总览与租户页面同属一个 Layout，Layout 不会重新挂载，
 * 因此必须在这里监听学校变化，否则会带着空的校区列表渲染。
 */
watch(
  () => currentSchool.value?.id,
  (id, old) => {
    if (!id || id === old) return
    resetCampus()
    // 辅导员只读角色没有校区权限，不能因此产生 403
    if (hasPerm('campus:read')) void loadCampuses(true)
  },
  { flush: 'post' },
)

export function clearSchool(): void {
  schoolState.currentId = ''
  localStorage.removeItem(STORAGE_KEY)
  resetCampus()
}

/** 加载可选学校：平台超管取全部学校，学校管理员只需本校信息。 */
export async function loadSchools(force = false): Promise<SchoolOption[]> {
  if (schoolState.loaded && !force) return schoolState.items
  try {
    if (isPlatformAdmin.value) {
      const items = await api.get<SchoolOption[]>('/admin/schools')
      schoolState.items = items
      // 不自动进入某校：平台超管在「平台总览 / 学校切换器」里主动选择
      const valid = items.some((s) => s.id === schoolState.currentId)
      if (!valid && schoolState.currentId) clearSchool()
    } else {
      schoolState.items = []
    }
    schoolState.loaded = true
  } catch (err) {
    console.error('[school] 加载学校列表失败', err)
    schoolState.items = []
  }
  return schoolState.items
}

export function schoolStatusLabel(status?: string): string {
  switch (status) {
    case 'active':
      return '已启用'
    case 'trial':
      return '试用中'
    case 'suspended':
      return '已停用'
    case 'archived':
      return '已归档'
    default:
      return '—'
  }
}

export function schoolStatusTone(status?: string): string {
  switch (status) {
    case 'active':
      return 'bg-teal-50 text-teal-700 border-teal-100'
    case 'trial':
      return 'bg-amber-50 text-amber-700 border-amber-100'
    case 'suspended':
      return 'bg-slate-100 text-slate-500 border-slate-200'
    default:
      return 'bg-slate-100 text-slate-400 border-slate-200'
  }
}
