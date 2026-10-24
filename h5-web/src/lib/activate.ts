/** 新生账号激活：表单校验与输入规范化。
 *
 * 抽成纯函数便于单测；规则需与后端 `password_strength_error` 保持一致。
 */

export interface ActivateInput {
  schoolId: string
  studentNo: string
  name: string
  idCardLast6: string
  password: string
  confirm: string
  consent: boolean
}

/** 身份证末位可能是 X，统一大写；只保留 6 位。 */
export function normalizeIdCardLast6(raw: string): string {
  return raw.replace(/\s+/g, '').toUpperCase().slice(-6)
}

/** 后端要求：不少于 8 位，且同时包含字母与数字。 */
export function passwordProblem(raw: string): string {
  if (raw.length < 8) return '密码不得少于 8 位'
  if (!/[a-zA-Z]/.test(raw) || !/\d/.test(raw)) return '密码需同时包含字母与数字'
  return ''
}

export function validateActivateForm(input: ActivateInput): string {
  if (!input.schoolId) return '请先选择你就读的学校'
  if (input.studentNo.trim().length < 4) return '请输入录取通知书上的学号'
  if (input.name.trim().length < 2) return '请输入与录取名单一致的姓名'
  if (!/^\d{5}[\dX]$/.test(normalizeIdCardLast6(input.idCardLast6))) {
    return '请输入身份证后 6 位（末位可能是 X）'
  }
  const problem = passwordProblem(input.password)
  if (problem) return problem
  if (input.password !== input.confirm) return '两次输入的密码不一致'
  if (!input.consent) return '请先阅读并同意个人信息处理告知'
  return ''
}

/** 把后端错误码翻译成「下一步该做什么」，避免学生卡在原地。 */
export function activationHint(code: string, message: string): string {
  if (code === 'CONFLICT') return '这个账号已经激活过了，请直接登录；忘记密码请联系辅导员'
  if (code === 'CONSENT_REQUIRED') return '告知内容有更新，请重新阅读并勾选同意'
  if (code === 'RATE_LIMITED') return '尝试次数过多，请 1 分钟后再试'
  if (code === 'SCHOOL_SUSPENDED') return '该学校暂未开放，请联系学校确认'
  return message || '激活失败，请稍后重试'
}
