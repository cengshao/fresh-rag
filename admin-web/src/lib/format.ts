/** 管理端展示格式化：ISO 风格日期、管理端状态字典与配色。 */
/** 通用字典（物资分类/环节类型/进度状态/字节数/截断）来自 @shared/format。 */

import {
  formatBytes,
  maskPhone,
  truncate,
  NODE_TYPE,
  POINT_CATEGORY,
  PROGRESS_STATUS,
  type Tone,
} from '@shared/format'

export { formatBytes, maskPhone, truncate, NODE_TYPE, POINT_CATEGORY, PROGRESS_STATUS, type Tone }

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function formatDate(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function relativeTime(value?: string | null): string {
  if (!value) return '—'
  const diff = Date.now() - new Date(value).getTime()
  if (Number.isNaN(diff)) return '—'
  const min = Math.floor(diff / 60000)
  if (min < 1) return '刚刚'
  if (min < 60) return `${min} 分钟前`
  const hour = Math.floor(min / 60)
  if (hour < 24) return `${hour} 小时前`
  const day = Math.floor(hour / 24)
  if (day < 30) return `${day} 天前`
  return formatDate(value)
}

export const DOC_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '待索引', tone: 'amber' },
  parsing: { label: '解析中', tone: 'blue' },
  indexing: { label: '整理中', tone: 'blue' },
  ready: { label: '已就绪', tone: 'green' },
  failed: { label: '索引失败', tone: 'red' },
  disabled: { label: '已停用', tone: 'slate' },
}

export const FLOW_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: '草稿', tone: 'slate' },
  published: { label: '已发布', tone: 'blue' },
  archived: { label: '已归档', tone: 'slate' },
}

export const CHECKIN_STATUS: Record<string, { label: string; tone: Tone }> = {
  not_started: { label: '未开始', tone: 'slate' },
  in_progress: { label: '办理中', tone: 'amber' },
  checked_in: { label: '已完成', tone: 'green' },
}

export const TONE_CLASS: Record<Tone, string> = {
  slate: 'bg-ink-900/[0.055] text-slateish-600',
  blue: 'bg-brand-50 text-brand-600',
  green: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-red-50 text-red-600',
  teal: 'bg-teal-500/10 text-teal-600',
}
