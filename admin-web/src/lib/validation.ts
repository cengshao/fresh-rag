/**
 * 管理端表单字段校验：把 FieldSpec 翻译成具体规则。
 *
 * 只依赖 @shared/validation 的纯函数，便于单测；同时作为 FormModal 与
 * 各原生表单的唯一校验入口，避免同一规则在两处写出不同口径。
 */

import {
  dateProblem,
  formatProblem,
  isBlank,
  normalizeText,
  numberProblem,
  passwordProblem,
  urlProblem,
} from '@shared/validation'
import type { FieldSpec } from './types'

/** 未显式声明 maxLength 时按控件类型的默认上限兜底。 */
export function fieldMaxLength(field: FieldSpec): number | undefined {
  if (field.maxLength) return field.maxLength
  switch (field.type) {
    case 'number':
    case 'switch':
    case 'color':
    case 'select':
      return undefined
    case 'password':
      return 64
    case 'textarea':
      return 5000
    case 'tags':
      return 500
    case 'image':
      return 500
    default:
      return 120
  }
}

function patternProblem(field: FieldSpec, text: string): string {
  if (!field.pattern) return ''
  try {
    const re = new RegExp(field.pattern)
    return re.test(text) ? '' : field.patternMessage || `${field.label}格式不正确`
  } catch {
    return ''
  }
}

export function validateField(field: FieldSpec, value: unknown): string {
  if (field.type === 'switch') return ''
  const label = field.label || '该项'
  const blank = isBlank(value)

  if (blank) {
    if (!field.required) return ''
    if (field.type === 'select') return `请选择${label}`
    if (field.type === 'date') return `请选择${label}`
    return `${label}不能为空`
  }

  if (field.type === 'number') {
    return numberProblem(value, {
      label,
      min: field.min,
      max: field.max,
      integer: field.integer,
      required: field.required,
    })
  }

  if (field.type === 'date') {
    const problem = dateProblem(value, label, field.required)
    if (problem) return problem
  }

  if (field.type === 'password') {
    const problem = passwordProblem(String(value ?? ''))
    if (problem) return problem
  }

  if (field.type === 'image') {
    const problem = urlProblem(value, label)
    if (problem) return problem
  }

  if (field.format) {
    const problem = formatProblem(field.format, value, label, field.required)
    if (problem) return problem
  }

  if (Array.isArray(value)) {
    const max = field.maxLength ?? 20
    if (value.length > max) return `${label}最多填写 ${max} 项`
    const tooLong = value.find((item) => normalizeText(item).length > 40)
    if (tooLong) return `${label}中单项不能超过 40 个字符`
    return ''
  }

  const text = normalizeText(value)
  if (field.minLength && text.length < field.minLength) {
    return `${label}至少 ${field.minLength} 个字符`
  }
  const max = fieldMaxLength(field)
  if (max && text.length > max) return `${label}不能超过 ${max} 个字符`
  return patternProblem(field, text)
}

export function validateFields(
  fields: FieldSpec[],
  form: Record<string, unknown>,
): Record<string, string> {
  const errors: Record<string, string> = {}
  for (const field of fields) {
    const problem = validateField(field, form[field.key])
    if (problem) errors[field.key] = problem
  }
  return errors
}
