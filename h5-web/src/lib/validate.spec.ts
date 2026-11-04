import { describe, expect, it } from 'vitest'
import {
  firstError,
  hasError,
  validateActivate,
  validateArrival,
  validateDynamicFields,
  validateGreenChannel,
  validatePasswordChange,
  validateStudentLogin,
} from './validate'

const NOW = new Date('2026-09-01T10:00:00')

describe('学生登录校验', () => {
  it('学号、密码、同意项逐项拦截', () => {
    const errors = validateStudentLogin({
      schoolId: '',
      studentNo: '12',
      password: '123',
      consent: false,
    })
    expect(errors.schoolId).toContain('学校')
    expect(errors.studentNo).toContain('至少 4 位')
    expect(errors.password).toBe('密码至少 6 位')
    expect(errors.consent).toContain('个人信息处理告知')
    expect(hasError(errors)).toBe(true)
  })

  it('合法输入无错误', () => {
    const errors = validateStudentLogin({
      schoolId: 'school-1',
      studentNo: '2026A001',
      password: 'Qm123456',
      consent: true,
    })
    expect(hasError(errors)).toBe(false)
  })

  it('学号含空格或特殊字符时提示', () => {
    expect(
      validateStudentLogin({ schoolId: 's', studentNo: '2026 001', password: 'Qm123456', consent: true })
        .studentNo,
    ).toContain('字母、数字')
  })
})

describe('行程登记校验', () => {
  const base = {
    arriveAt: '2026-09-02T08:30',
    transportNo: 'G7022',
    station: '南京南站',
    companions: 1,
    note: '',
  }

  it('正常行程通过', () => {
    expect(hasError(validateArrival(base, NOW))).toBe(false)
  })

  it('过去的时间、超长备注与人数越界被拦截', () => {
    const errors = validateArrival(
      { ...base, arriveAt: '2026-08-01T08:00', companions: 9, note: 'x'.repeat(101) },
      NOW,
    )
    expect(errors.arriveAt).toContain('不能早于今天')
    expect(errors.companions).toContain('0-6')
    expect(errors.note).toContain('100')
  })

  it('车次号不能是奇怪字符', () => {
    expect(validateArrival({ ...base, transportNo: 'G70<script>' }, NOW).transportNo).toContain(
      '字母、数字',
    )
  })
})

describe('绿色通道校验', () => {
  it('说明太短、手机号不合法时给出提示', () => {
    const errors = validateGreenChannel({ reason: '困难', amount: '', contact: '138', note: '' })
    expect(errors.reason).toContain('至少 10 个字')
    expect(errors.contact).toContain('11 位手机号')
  })

  it('金额必须是数字且不超过上限', () => {
    expect(
      validateGreenChannel({ reason: '家庭主要收入来源单一，劳动力不足', amount: 'abc', contact: '', note: '' })
        .amount,
    ).toContain('数字')
    expect(
      validateGreenChannel({ reason: '家庭主要收入来源单一，劳动力不足', amount: '999999', contact: '', note: '' })
        .amount,
    ).toContain('不能大于')
  })

  it('合法申请通过', () => {
    const errors = validateGreenChannel({
      reason: '家庭主要收入来源为务农，今年受灾导致收入锐减',
      amount: '6800',
      contact: '13800138000',
      note: '已办理助学贷款',
    })
    expect(hasError(errors)).toBe(false)
  })
})

describe('改密校验', () => {
  it('区分空值、弱口令与两次不一致', () => {
    expect(validatePasswordChange('', '12345678', '').newPassword).toContain('字母与数字')
    expect(validatePasswordChange('Old@12345', 'Old@12345', 'Old@12345').newPassword).toContain('不能与当前密码相同')
    const errors = validatePasswordChange('Old@12345', 'New@12345', 'New@54321')
    expect(errors.confirm).toContain('不一致')
    expect(firstError(errors)).toBe('两次输入的密码不一致')
  })
})

describe('流程动态字段校验', () => {
  const fields = [
    { key: 'phone', label: '手机号', type: 'phone', required: true },
    { key: 'date', label: '到校日期', type: 'date', required: false },
    { key: 'note', label: '备注', type: 'textarea', required: false },
    { key: 'pick', label: '选项', type: 'radio', required: false, options: ['A', 'B'] },
  ]

  it('必填为空、手机号不合法、日期非法都能定位到字段', () => {
    const errors = validateDynamicFields(fields, {
      phone: '1380013',
      date: '2026-13-01',
      note: 'x'.repeat(1001),
      pick: 'C',
    })
    expect(errors.phone).toContain('11 位手机号')
    expect(errors.date).toContain('有效日期')
    expect(errors.note).toContain('1000')
    expect(errors.pick).toContain('选项')
  })

  it('合法输入无错误', () => {
    const errors = validateDynamicFields(fields, {
      phone: '13800138000',
      date: '2026-09-01',
      note: '正常',
      pick: 'A',
    })
    expect(hasError(errors)).toBe(false)
  })
})

describe('激活表单校验', () => {
  it('身份证后 6 位需为 5 位数字加数字或 X', () => {
    const errors = validateActivate({
      schoolId: 's1',
      studentNo: '2026A001',
      name: '张三',
      idCardLast6: '12345Y',
      password: 'Qm123456',
      confirm: 'Qm123456',
      consent: true,
    })
    expect(errors.idCardLast6).toContain('身份证后 6 位')
  })
})
