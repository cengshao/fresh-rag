/** 展示格式化与状态字典。 */

export type Tone = 'slate' | 'blue' | 'green' | 'amber' | 'red' | 'teal'

export const TONE: Record<Tone, string> = {
  slate: 'bg-ink-900/[0.055] text-muted-500',
  blue: 'bg-brand-50 text-brand-600',
  green: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-red-50 text-red-600',
  teal: 'bg-teal-500/10 text-teal-600',
}

export const PROGRESS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '待办理', tone: 'slate' },
  in_progress: { label: '进行中', tone: 'amber' },
  submitted: { label: '待核验', tone: 'blue' },
  verified: { label: '已通过', tone: 'green' },
  completed: { label: '已完成', tone: 'green' },
  rejected: { label: '已驳回', tone: 'red' },
  skipped: { label: '已跳过', tone: 'slate' },
}

export const NODE_TYPE: Record<string, string> = {
  form: '信息填写',
  material: '材料上传',
  verify: '现场核验',
  payment: '费用缴纳',
  offline: '线下办理',
  notice: '提示说明',
}

export const POINT_CATEGORY: Record<string, string> = {
  gate: '校门',
  checkin: '报到点',
  dorm: '宿舍',
  teaching: '教学楼',
  canteen: '食堂',
  library: '图书馆',
  medical: '医疗',
  service: '服务',
  parking: '停车场',
  sports: '运动场馆',
  other: '其他',
}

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
  const p = (n: number) => String(n).padStart(2, '0')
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
  if (!text) return ''
  return text.length > len ? `${text.slice(0, len)}…` : text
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
