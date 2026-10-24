import { describe, expect, it } from 'vitest'
import {
  activationHint,
  normalizeIdCardLast6,
  passwordProblem,
  validateActivateForm,
  type ActivateInput,
} from './activate'

function form(overrides: Partial<ActivateInput> = {}): ActivateInput {
  return {
    schoolId: 'school-1',
    studentNo: '202601Q001',
    name: '陈知遥',
    idCardLast6: '011234',
    password: 'NewPass2026',
    confirm: 'NewPass2026',
    consent: true,
    ...overrides,
  }
}

describe('normalizeIdCardLast6', () => {
  it('去掉空格并大写，只留最后 6 位', () => {
    expect(normalizeIdCardLast6(' 3501 0220 0801 0112 3x ')).toBe('01123X')
    expect(normalizeIdCardLast6('011234')).toBe('011234')
  })
})

describe('passwordProblem', () => {
  it('少于 8 位被拒', () => {
    expect(passwordProblem('abc123')).toContain('8 位')
  })

  it('纯数字或纯字母被拒', () => {
    expect(passwordProblem('12345678')).toContain('字母与数字')
    expect(passwordProblem('abcdefgh')).toContain('字母与数字')
  })

  it('合法密码通过', () => {
    expect(passwordProblem('NewPass2026')).toBe('')
  })
})

describe('validateActivateForm', () => {
  it('完整表单通过', () => {
    expect(validateActivateForm(form())).toBe('')
  })

  it('缺学校、学号、姓名分别给出提示', () => {
    expect(validateActivateForm(form({ schoolId: '' }))).toContain('学校')
    expect(validateActivateForm(form({ studentNo: '12' }))).toContain('学号')
    expect(validateActivateForm(form({ name: '陈' }))).toContain('姓名')
  })

  it('身份证后 6 位格式不对时拦截', () => {
    expect(validateActivateForm(form({ idCardLast6: '12X45X' }))).toContain('身份证')
    expect(validateActivateForm(form({ idCardLast6: '1234' }))).toContain('身份证')
    // 末位 X 是合法校验位
    expect(validateActivateForm(form({ idCardLast6: '11234X' }))).toBe('')
    expect(validateActivateForm(form({ idCardLast6: '12345X' }))).toBe('')
  })

  it('两次密码不一致时拦截', () => {
    expect(validateActivateForm(form({ confirm: 'NewPass2027' }))).toContain('不一致')
  })

  it('未勾选告知时拦截', () => {
    expect(validateActivateForm(form({ consent: false }))).toContain('告知')
  })
})

describe('activationHint', () => {
  it('按错误码给出下一步动作', () => {
    expect(activationHint('CONFLICT', '')).toContain('已经激活')
    expect(activationHint('RATE_LIMITED', '')).toContain('1 分钟')
    expect(activationHint('CONSENT_REQUIRED', '')).toContain('告知')
  })

  it('未知错误码回退到后端文案', () => {
    expect(activationHint('VALIDATION_ERROR', '该学号不在名单中')).toBe('该学号不在名单中')
    expect(activationHint('', '')).toBe('激活失败，请稍后重试')
  })
})
