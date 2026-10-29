/** 前后端共用的字段错误解析（后端 422 detail 结构）。 */

export interface FieldErrorItem {
  field?: string
  msg?: string
}

export function parseFieldErrors(detail: unknown): Record<string, string> {
  if (!Array.isArray(detail)) return {}
  const result: Record<string, string> = {}
  for (const item of detail) {
    if (!item || typeof item !== 'object') continue
    const row = item as FieldErrorItem
    const field = String(row.field || '').split('.').filter(Boolean).pop() || ''
    const msg = String(row.msg || '').trim()
    if (field && msg && !result[field]) result[field] = msg
  }
  return result
}
