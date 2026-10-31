/** H5 展示格式化：中文友好日期、移动端文案与配色。 */
/** 通用字典（物资分类/环节类型/进度状态）来自 @shared/format。 */

import {
  NODE_TYPE as NODE_TYPE_META,
  POINT_CATEGORY,
  PROGRESS_STATUS,
  truncate as truncateText,
  type Tone,
} from '@shared/format'

export { POINT_CATEGORY, type Tone }

export const TONE: Record<Tone, string> = {
  slate: 'bg-ink-900/[0.055] text-muted-500',
  blue: 'bg-brand-50 text-brand-600',
  green: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-red-50 text-red-600',
  teal: 'bg-teal-500/10 text-teal-600',
}

/** H5 只展示中文标签，不展示环节说明 */
export const NODE_TYPE: Record<string, string> = Object.fromEntries(
  Object.entries(NODE_TYPE_META).map(([key, meta]) => [key, meta.label]),
)

export const PROGRESS = PROGRESS_STATUS

export const CAT_COLOR: Record<string, string> = {
  gate: '#0E379F',
  checkin: '#1E5EFF',
  dorm: '#00A08B',
  teaching: '#5B86FF',
  canteen: '#F59E0B',
  library: '#8B5CF6',
  medical: '#EF4444',
  service: '#0EA5E9',
  parking: '#64748B',
  sports: '#16A34A',
  other: '#94A3B8',
}

export function formatDate(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日`
}

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function relativeTime(value?: string | null): string {
  if (!value) return ''
  const diff = Date.now() - new Date(value).getTime()
  if (Number.isNaN(diff)) return ''
  const min = Math.floor(diff / 60000)
  if (min < 1) return '刚刚'
  if (min < 60) return `${min} 分钟前`
  const h = Math.floor(min / 60)
  if (h < 24) return `${h} 小时前`
  return `${Math.floor(h / 24)} 天前`
}

export function truncate(text: string, len = 60): string {
  return truncateText(text, len)
}

/** 高德导航 URI（H5 唤起 App / 网页导航） */
export function amapNavUrl(point: { longitude: number; latitude: number; name: string }, mode = 'walk'): string {
  return `https://uri.amap.com/navigation?to=${point.longitude},${point.latitude},${encodeURIComponent(
    point.name,
  )}&mode=${mode}&coordinate=gaode&callnative=1`
}

export function amapMarkerUrl(point: { longitude: number; latitude: number; name: string }): string {
  return `https://uri.amap.com/marker?position=${point.longitude},${point.latitude}&name=${encodeURIComponent(
    point.name,
  )}`
}
