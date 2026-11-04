/** H5 端表单校验：登录、激活、行程、绿色通道、改密与流程表单共用。
 *
 * 规则集中在 @shared/validation，这里只负责把「哪一项错了」映射成字段级提示，
 * 便于页面把红字显示在对应输入框下方。
 */

import {
  dateProblem,
  isBlank,
  lengthProblem,
  mobileProblem,
  normalizeMobile,
  normalizeText,
  numberProblem,
  passwordProblem,
  studentNoProblem,
  type FieldFormat,
} from '@shared/validation'

export type FormErrors = Record<string, string>

export function firstError(errors: FormErrors): string {
  return Object.values(errors).find(Boolean) || ''
}

export function hasError(errors: FormErrors): boolean {
  return Object.values(errors).some(Boolean)
}

/* ---------------- 学生登录 ---------------- */

export interface StudentLoginInput {
  schoolId: string
  studentNo: string
  password: string
  consent: boolean
}

export function validateStudentLogin(input: StudentLoginInput): FormErrors {
  const errors: FormErrors = {}
  if (!input.schoolId) errors.schoolId = '请先选择你就读的学校'
  errors.studentNo = studentNoProblem(input.studentNo)
  if (!input.password) errors.password = '请输入登录密码'
  else if (input.password.length < 6) errors.password = '密码至少 6 位'
  else if (input.password.length > 64) errors.password = '密码不能超过 64 位'
  if (!input.consent) errors.consent = '请先阅读并同意个人信息处理告知'
  return errors
}

/* ---------------- 行程登记 ---------------- */

export interface ArrivalInput {
  arriveAt: string
  transportNo: string
  station: string
  companions: number
  note: string
}

const TRANSPORT_RE = /^[A-Za-z0-9\u4e00-\u9fa5]{1,20}$/

export function validateArrival(input: ArrivalInput, now = new Date()): FormErrors {
  const errors: FormErrors = {}
  const raw = normalizeText(input.arriveAt)
  if (!raw) {
    errors.arriveAt = '请选择到站时间'
  } else {
    const at = new Date(raw)
    if (Number.isNaN(at.getTime())) {
      errors.arriveAt = '到站时间格式不正确'
    } else if (at.getTime() < now.getTime() - 24 * 3600 * 1000) {
      errors.arriveAt = '到站时间不能早于今天'
    } else if (at.getTime() > now.getTime() + 90 * 24 * 3600 * 1000) {
      errors.arriveAt = '到站时间超过 90 天，请确认是否填错'
    }
  }

  const transportNo = normalizeText(input.transportNo)
  if (transportNo && !TRANSPORT_RE.test(transportNo)) {
    errors.transportNo = '车次/航班号只能用字母、数字或中文，最多 20 位'
  }
  if (transportNo.length > 20) errors.transportNo = '车次/航班号不能超过 20 位'

  const station = normalizeText(input.station)
  if (station.length > 40) errors.station = '到达站点不能超过 40 个字符'

  const companions = Number(input.companions)
  if (!Number.isFinite(companions) || !Number.isInteger(companions)) {
    errors.companions = '随行人数必须是整数'
  } else if (companions < 0 || companions > 6) {
    errors.companions = '随行人数需在 0-6 人之间'
  }

  if (normalizeText(input.note).length > 100) errors.note = '备注不能超过 100 个字符'
  return errors
}

/* ---------------- 绿色通道 ---------------- */

export interface GreenChannelInput {
  reason: string
  amount: string
  contact: string
  note: string
}

export function validateGreenChannel(input: GreenChannelInput): FormErrors {
  const errors: FormErrors = {}
  const reason = normalizeText(input.reason)
  if (!reason) errors.reason = '请说明家庭情况'
  else if (reason.length < 10) errors.reason = '情况说明至少 10 个字，便于资助中心审核'
  else if (reason.length > 500) errors.reason = '情况说明不能超过 500 个字'

  const amount = normalizeText(input.amount)
  if (amount) {
    const problem = numberProblem(amount, { label: '缓交金额', min: 0, max: 100000 })
    if (problem) errors.amount = `${problem}（元）`
    else if (!/^\d+(\.\d{1,2})?$/.test(amount)) errors.amount = '金额最多保留两位小数'
  }

  errors.contact = mobileProblem(input.contact, '联系电话', true)
  if (normalizeText(input.note).length > 100) errors.note = '备注不能超过 100 个字符'
  return errors
}

/* ---------------- 账号激活 ---------------- */

export interface ActivateInput {
  schoolId: string
  studentNo: string
  name: string
  idCardLast6: string
  password: string
  confirm: string
  consent: boolean
}

export function validateActivate(input: ActivateInput): FormErrors {
  const errors: FormErrors = {}
  if (!input.schoolId) errors.schoolId = '请先选择你就读的学校'

  const studentNo = normalizeText(input.studentNo)
  if (!studentNo) errors.studentNo = '请输入录取通知书上的学号'
  else if (!/^[A-Za-z0-9_-]{4,40}$/.test(studentNo)) {
    errors.studentNo = '学号应为 4-40 位字母、数字或 - _'
  }

  const name = normalizeText(input.name)
  if (!name) errors.name = '请输入与录取名单一致的姓名'
  else if (name.length < 2) errors.name = '姓名至少 2 个字符'
  else if (name.length > 40) errors.name = '姓名不能超过 40 个字符'

  const tail = normalizeText(input.idCardLast6).toUpperCase()
  if (!/^\d{5}[\dX]$/.test(tail)) errors.idCardLast6 = '请输入身份证后 6 位（末位可能是 X）'

  const problem = passwordProblem(input.password)
  if (problem) errors.password = problem
  if (!input.confirm) errors.confirm = '请再次输入密码'
  else if (input.confirm !== input.password) errors.confirm = '两次输入的密码不一致'
  if (!input.consent) errors.consent = '请先阅读并同意个人信息处理告知'
  return errors
}

/* ---------------- 修改密码 ---------------- */

export function validatePasswordChange(
  oldPassword: string,
  newPassword: string,
  confirm: string,
): FormErrors {
  const errors: FormErrors = {}
  if (!oldPassword) errors.oldPassword = '请输入当前密码'
  const problem = passwordProblem(newPassword)
  if (problem) errors.newPassword = problem
  else if (newPassword === oldPassword) errors.newPassword = '新密码不能与当前密码相同'
  if (!confirm) errors.confirm = '请再次输入新密码'
  else if (confirm !== newPassword) errors.confirm = '两次输入的密码不一致'
  return errors
}

/* ---------------- 流程表单（动态字段） ---------------- */

export interface DynamicField {
  key: string
  label: string
  type: string
  required: boolean
  options?: string[]
}

export function validateDynamicFields(
  fields: DynamicField[],
  values: Record<string, string>,
): FormErrors {
  const errors: FormErrors = {}
  for (const field of fields) {
    const raw = values[field.key] ?? ''
    const label = field.label || '该项'
    if (isBlank(raw)) {
      if (field.required) errors[field.key] = `请填写${label}`
      continue
    }
    if (field.type === 'phone') {
      const problem = mobileProblem(raw, label, field.required)
      if (problem) errors[field.key] = problem
      continue
    }
    if (field.type === 'date') {
      const problem = dateProblem(raw, label, field.required)
      if (problem) errors[field.key] = problem
      continue
    }
    if (field.type === 'radio' && field.options?.length && !field.options.includes(normalizeText(raw))) {
      errors[field.key] = `请从选项中选择${label}`
      continue
    }
    const max = field.type === 'textarea' ? 1000 : 200
    const problem = lengthProblem(raw, 1, max, label)
    if (problem) errors[field.key] = problem
  }
  return errors
}

/** 按格式校验单个值，供新增字段类型时复用 */
export function valueProblem(format: FieldFormat, value: unknown, label: string, required = false): string {
  if (format === 'mobile') return mobileProblem(value, label, required)
  if (format === 'studentNo') return studentNoProblem(value, label)
  if (format === 'password') return passwordProblem(String(value ?? ''))
  return ''
}

export { normalizeMobile }
