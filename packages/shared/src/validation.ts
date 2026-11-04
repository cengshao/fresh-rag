/**
 * 两端共用的输入校验规则。
 *
 * 约定：所有函数返回「可直接展示给用户的中文提示」，空串表示通过。
 * 规则与后端保持一致（手机号 `1[3-9]\\d{9}`、密码 ≥8 位且字母+数字、学号 4-40 位），
 * 前端先拦一道，避免用户填完才被后端打回。
 */

export type FieldFormat =
  | 'mobile'
  | 'email'
  | 'url'
  | 'username'
  | 'password'
  | 'studentNo'
  | 'name'
  | 'code'
  | 'idcard'
  | 'longitude'
  | 'latitude'

export const LIMITS = {
  username: { min: 3, max: 64 },
  /** 登录口令只校验长度，强度留给设置/改密环节 */
  loginPassword: { min: 6, max: 128 },
  password: { min: 8, max: 64 },
  studentNo: { min: 4, max: 40 },
  name: { min: 2, max: 40 },
  search: { max: 40 },
} as const

const MOBILE_RE = /^1[3-9]\d{9}$/
const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.@-]*$/
const STUDENT_NO_RE = /^[A-Za-z0-9][A-Za-z0-9_-]*$/
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]*$/
const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/
const ID_CARD_RE = /^\d{17}[\dXx]$/
const URL_RE = /^https?:\/\/[^\s]+$/i
const SEPARATORS = /[\s\-–—.()\u3000]/g

/** 全角转半角并去掉首尾空白；空值统一成空串。 */
export function normalizeText(value: unknown): string {
  if (value === null || value === undefined) return ''
  return String(value).normalize('NFKC').trim()
}

/** 只保留数字（全角数字会先转半角），用于手机号、金额等输入框。 */
export function toDigits(value: unknown): string {
  return normalizeText(value).replace(/\D/g, '')
}

/** 容忍空格、短横线、括号：Excel 复制过来的手机号很常见。 */
export function normalizeMobile(value: unknown): string {
  return normalizeText(value).replace(SEPARATORS, '')
}

export function isMobile(value: unknown): boolean {
  return MOBILE_RE.test(normalizeMobile(value))
}

export function isEmail(value: unknown): boolean {
  return EMAIL_RE.test(normalizeText(value))
}

export function isUsername(value: unknown): boolean {
  return USERNAME_RE.test(normalizeText(value))
}

export function isUrl(value: unknown): boolean {
  return URL_RE.test(normalizeText(value))
}

export function isBlank(value: unknown): boolean {
  if (value === null || value === undefined) return true
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'boolean') return false
  if (typeof value === 'number') return Number.isNaN(value)
  return normalizeText(value) === ''
}

/** 与后端 `password_strength_error` 一致：≥8 位，且不能是纯数字或纯字母。 */
export function passwordProblem(value: string, min = LIMITS.password.min): string {
  const raw = String(value ?? '')
  if (!raw) return '请输入密码'
  if (raw.length < min) return `密码长度不得少于 ${min} 位`
  if (raw.length > LIMITS.password.max) return `密码长度不得超过 ${LIMITS.password.max} 位`
  if (/^\d+$/.test(raw) || /^[A-Za-z]+$/.test(raw)) {
    return '密码需同时包含字母与数字'
  }
  return ''
}

export function lengthProblem(
  value: string,
  min: number,
  max: number,
  label: string,
): string {
  const text = normalizeText(value)
  if (text.length < min) return `${label}至少 ${min} 个字符`
  if (text.length > max) return `${label}不能超过 ${max} 个字符`
  return ''
}

export function mobileProblem(value: unknown, label = '手机号', required = false): string {
  const raw = normalizeText(value)
  if (!raw) return required ? `请填写${label}` : ''
  const digits = normalizeMobile(raw)
  if (!MOBILE_RE.test(digits)) return `${label}格式不正确，请填写 11 位手机号`
  return ''
}

export function emailProblem(value: unknown, label = '邮箱', required = false): string {
  const raw = normalizeText(value)
  if (!raw) return required ? `请填写${label}` : ''
  if (raw.length > 120) return `${label}过长，请控制在 120 个字符以内`
  if (!EMAIL_RE.test(raw)) return `${label}格式不正确，例如 name@school.edu.cn`
  return ''
}

export function urlProblem(value: unknown, label = '链接'): string {
  const raw = normalizeText(value)
  if (!raw) return ''
  if (!URL_RE.test(raw)) return `${label}需以 http:// 或 https:// 开头`
  return ''
}

export function usernameProblem(value: unknown, label = '账号', min = LIMITS.username.min): string {
  const raw = normalizeText(value)
  if (!raw) return `请填写${label}`
  if (raw.length < min) return `${label}至少 ${min} 个字符`
  if (raw.length > LIMITS.username.max) return `${label}不能超过 ${LIMITS.username.max} 个字符`
  if (/\s/.test(String(value))) return `${label}不能包含空格`
  if (!USERNAME_RE.test(raw)) return `${label}只能使用字母、数字和 . _ @ -`
  return ''
}

export function studentNoProblem(value: unknown, label = '学号'): string {
  const raw = normalizeText(value)
  if (!raw) return `请填写${label}`
  if (raw.length < LIMITS.studentNo.min) return `${label}至少 ${LIMITS.studentNo.min} 位`
  if (raw.length > LIMITS.studentNo.max) return `${label}不能超过 ${LIMITS.studentNo.max} 位`
  if (!STUDENT_NO_RE.test(raw)) return `${label}只能使用字母、数字和 - _`
  return ''
}

export function codeProblem(value: unknown, label = '编码', min = 1): string {
  const raw = normalizeText(value)
  if (!raw) return `请填写${label}`
  if (raw.length < min) return `${label}至少 ${min} 个字符`
  if (raw.length > 40) return `${label}不能超过 40 个字符`
  if (!CODE_RE.test(raw)) return `${label}只能使用字母、数字和 - _`
  return ''
}

export function nameProblem(value: unknown, label = '姓名', min = LIMITS.name.min): string {
  const raw = normalizeText(value)
  if (!raw) return `请填写${label}`
  if (raw.length < min) return `${label}至少 ${min} 个字符`
  if (raw.length > LIMITS.name.max) return `${label}不能超过 ${LIMITS.name.max} 个字符`
  if (/[<>{}\\]/.test(raw)) return `${label}包含不支持的字符`
  return ''
}

export function idCardProblem(value: unknown, required = false): string {
  const raw = normalizeText(value)
  if (!raw) return required ? '请填写身份证号' : ''
  if (!ID_CARD_RE.test(raw)) return '身份证号应为 18 位，末位可能是 X'
  return ''
}

export function numberProblem(
  value: unknown,
  opts: { label?: string; min?: number; max?: number; integer?: boolean; required?: boolean } = {},
): string {
  const { label = '数值', min, max, integer, required } = opts
  if (isBlank(value)) return required ? `请填写${label}` : ''
  const num = typeof value === 'number' ? value : Number(normalizeText(value))
  if (!Number.isFinite(num)) return `${label}必须是数字`
  if (integer && !Number.isInteger(num)) return `${label}必须是整数`
  if (min !== undefined && num < min) return `${label}不能小于 ${min}`
  if (max !== undefined && num > max) return `${label}不能大于 ${max}`
  return ''
}

export function longitudeProblem(value: unknown, required = false): string {
  return numberProblem(value, {
    label: '经度',
    min: 73,
    max: 136,
    required,
  })
}

export function latitudeProblem(value: unknown, required = false): string {
  return numberProblem(value, { label: '纬度', min: 3, max: 54, required })
}

export function dateProblem(value: unknown, label = '日期', required = false): string {
  const raw = normalizeText(value)
  if (!raw) return required ? `请选择${label}` : ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) return `${label}格式应为 年-月-日`
  const parsed = new Date(`${raw}T00:00:00`)
  if (Number.isNaN(parsed.getTime())) return `${label}不是有效日期`
  const [y, m, d] = raw.split('-').map(Number)
  if (parsed.getFullYear() !== y || parsed.getMonth() + 1 !== m || parsed.getDate() !== d) {
    return `${label}不是有效日期`
  }
  if (y < 2000 || y > 2100) return `${label}年份需在 2000-2100 之间`
  return ''
}

/** 按格式名分派校验；未设置格式返回空串。 */
export function formatProblem(
  format: FieldFormat | undefined,
  value: unknown,
  label: string,
  required = false,
): string {
  if (!format) return ''
  if (isBlank(value)) return required ? `请填写${label}` : ''
  switch (format) {
    case 'mobile':
      return mobileProblem(value, label, required)
    case 'email':
      return emailProblem(value, label, required)
    case 'url':
      return urlProblem(value, label)
    case 'username':
      return usernameProblem(value, label)
    case 'password':
      return passwordProblem(String(value ?? ''))
    case 'studentNo':
      return studentNoProblem(value, label)
    case 'name':
      return nameProblem(value, label)
    case 'code':
      return codeProblem(value, label)
    case 'idcard':
      return idCardProblem(value, required)
    case 'longitude':
      return longitudeProblem(value, required)
    case 'latitude':
      return latitudeProblem(value, required)
    default:
      return ''
  }
}
