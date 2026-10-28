/** 展示层格式化与枚举字典。 */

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

export function formatBytes(bytes?: number): string {
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let i = 0
  let value = bytes
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i += 1
  }
  return `${value.toFixed(i === 0 ? 0 : 1)} ${units[i]}`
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

export const NODE_TYPE: Record<string, { label: string; hint: string }> = {
  form: { label: '信息填写', hint: '新生填写表单字段' },
  material: { label: '材料上传', hint: '上传证件照片或 PDF' },
  verify: { label: '现场核验', hint: '辅导员审核后通过' },
  payment: { label: '费用缴纳', hint: '线上支付或现场登记' },
  offline: { label: '线下办理', hint: '到指定地点领取物品' },
  notice: { label: '提示说明', hint: '仅展示说明，不计入进度' },
}

export const CHECKIN_STATUS: Record<string, { label: string; tone: Tone }> = {
  not_started: { label: '未开始', tone: 'slate' },
  in_progress: { label: '办理中', tone: 'amber' },
  checked_in: { label: '已完成', tone: 'green' },
}

export const PROGRESS_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '待办理', tone: 'slate' },
  in_progress: { label: '进行中', tone: 'amber' },
  submitted: { label: '待核验', tone: 'blue' },
  verified: { label: '已通过', tone: 'green' },
  completed: { label: '已完成', tone: 'green' },
  rejected: { label: '已驳回', tone: 'red' },
  skipped: { label: '已跳过', tone: 'slate' },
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

export type Tone = 'slate' | 'blue' | 'green' | 'amber' | 'red' | 'teal'

export const TONE_CLASS: Record<Tone, string> = {
  slate: 'bg-ink-900/[0.055] text-slateish-600',
  blue: 'bg-brand-50 text-brand-600',
  green: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-red-50 text-red-600',
  teal: 'bg-teal-500/10 text-teal-600',
}

export function truncate(text: string, len = 80): string {
  if (!text) return ''
  return text.length > len ? `${text.slice(0, len)}…` : text
}
