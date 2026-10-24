/** 学校数据包导入：结果结构、汇总与文案。
 *
 * 抽成纯函数，便于单测；组件只负责上传与展示。
 */

export interface PackAdminCredential {
  username: string
  password: string
  generated: boolean
}

export interface PackSection {
  created: number
  updated: number
  skipped: number
  failed: number
  note: string
}

export type PackStatus = 'created' | 'updated' | 'skipped' | 'failed'

export interface PackResult {
  code: string
  name: string
  status: PackStatus
  sections: Record<string, PackSection>
  errors: string[]
  school_id: string | null
  admin: PackAdminCredential | null
}

export interface PackImportResponse {
  dry_run: boolean
  files: number
  packages: number
  results: PackResult[]
}

export const PACK_STATUS_LABEL: Record<PackStatus, string> = {
  created: '新建',
  updated: '更新',
  skipped: '跳过',
  failed: '失败',
}

export const STATUS_TONE: Record<PackStatus, 'green' | 'blue' | 'slate' | 'red'> = {
  created: 'green',
  updated: 'blue',
  skipped: 'slate',
  failed: 'red',
}

export interface PackTotals {
  created: number
  updated: number
  skipped: number
  failed: number
}

/** 汇总所有段落的增删改数量。 */
export function summarizeSections(sections: Record<string, PackSection>): PackTotals {
  const totals: PackTotals = { created: 0, updated: 0, skipped: 0, failed: 0 }
  Object.values(sections).forEach((section) => {
    totals.created += section.created
    totals.updated += section.updated
    totals.skipped += section.skipped
    totals.failed += section.failed
  })
  return totals
}

/** 整批汇总：失败的学校整体计一次失败。 */
export function summarizeImport(response: PackImportResponse | null): PackTotals {
  const totals: PackTotals = { created: 0, updated: 0, skipped: 0, failed: 0 }
  if (!response) return totals
  response.results.forEach((item) => {
    const one = summarizeSections(item.sections)
    totals.created += one.created
    totals.updated += one.updated
    totals.skipped += one.skipped
    totals.failed += one.failed + (item.status === 'failed' ? 1 : 0)
  })
  return totals
}

/** 本次真正创建出来的管理员账号（密码只在这里出现一次）。 */
export function createdAdmins(
  response: PackImportResponse | null,
): Array<PackAdminCredential & { code: string; name: string }> {
  if (!response) return []
  return response.results
    .filter((item) => item.admin !== null)
    .map((item) => ({ ...(item.admin as PackAdminCredential), code: item.code, name: item.name }))
}

/** 单个段落的摘要文案，如「+3 / ~1 / -2」。 */
export function sectionText(section: PackSection | undefined): string {
  if (!section) return ''
  const parts: string[] = []
  if (section.created) parts.push(`+${section.created}`)
  if (section.updated) parts.push(`~${section.updated}`)
  if (section.skipped) parts.push(`=${section.skipped}`)
  if (section.failed) parts.push(`-${section.failed}`)
  return parts.join(' / ')
}

/** 校验阶段给用户的一句话结论。 */
export function validationHint(item: PackResult): string {
  if (item.status === 'failed') return item.errors[0] || '校验未通过'
  const validate = item.sections.validate
  if (validate?.note) return `校验通过，${validate.note}`
  const adminNote = item.sections.admin?.note
  if (adminNote) return adminNote
  return '校验通过，可执行导入'
}

/** 是否还有待人工确认/需要提示的内容。 */
export function hasWarnings(item: PackResult): boolean {
  return item.errors.length > 0 || Object.values(item.sections).some((s) => s.failed > 0)
}
