/** 两端共用的格式化工具与展示字典。 */

export type Tone = 'slate' | 'blue' | 'green' | 'amber' | 'red' | 'teal'

export function formatBytes(bytes?: number): string {
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let index = 0
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`
}

export function maskPhone(phone: string): string {
  return phone.length >= 7 ? `${phone.slice(0, 3)}****${phone.slice(-4)}` : phone
}

export function truncate(text: string, len = 80): string {
  if (!text) return ''
  return text.length > len ? `${text.slice(0, len)}…` : text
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

export const PROGRESS_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '待办理', tone: 'slate' },
  in_progress: { label: '进行中', tone: 'amber' },
  submitted: { label: '待核验', tone: 'blue' },
  verified: { label: '已通过', tone: 'green' },
  completed: { label: '已完成', tone: 'green' },
  rejected: { label: '已驳回', tone: 'red' },
  skipped: { label: '已跳过', tone: 'slate' },
}

export const NODE_TYPE: Record<string, { label: string; hint: string }> = {
  form: { label: '信息填写', hint: '新生填写表单字段' },
  material: { label: '材料上传', hint: '上传证件照片或 PDF' },
  verify: { label: '现场核验', hint: '辅导员审核后通过' },
  payment: { label: '费用缴纳', hint: '线上支付或现场登记' },
  offline: { label: '线下办理', hint: '到指定地点领取物品' },
  notice: { label: '提示说明', hint: '仅展示说明，不计入进度' },
}
