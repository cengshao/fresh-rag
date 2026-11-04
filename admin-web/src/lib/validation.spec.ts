import { describe, expect, it } from 'vitest'
import { isMobile, normalizeMobile, passwordProblem } from '@shared/validation'
import { fieldMaxLength, validateField, validateFields } from './validation'
import type { FieldSpec } from './types'

describe('字段校验：基础规则', () => {
  it('必填为空时给出中文提示', () => {
    const field: FieldSpec = { key: 'name', label: '学校全称', required: true }
    expect(validateField(field, '   ')).toBe('学校全称不能为空')
    expect(validateField(field, '启明大学')).toBe('')
  })

  it('非必填为空直接放过', () => {
    const field: FieldSpec = { key: 'phone', label: '手机号', format: 'mobile' }
    expect(validateField(field, '')).toBe('')
    expect(validateField(field, null)).toBe('')
  })

  it('手机号容忍空格与短横线，位数不对给出提示', () => {
    const field: FieldSpec = { key: 'phone', label: '手机号', format: 'mobile' }
    expect(validateField(field, '138 0013 8000')).toBe('')
    expect(validateField(field, '138-0013-8000')).toBe('')
    expect(validateField(field, '1380013800')).toContain('11 位手机号')
    expect(validateField(field, '23800138000')).toContain('11 位手机号')
  })

  it('邮箱与网址按格式拦截', () => {
    expect(validateField({ key: 'e', label: '邮箱', format: 'email' }, 'a@b')).toContain('格式')
    expect(validateField({ key: 'e', label: '邮箱', format: 'email' }, 'a@b.edu.cn')).toBe('')
    expect(validateField({ key: 'w', label: '官网', format: 'url' }, 'www.x.edu.cn')).toContain(
      'http',
    )
    expect(validateField({ key: 'w', label: '官网', format: 'url' }, 'https://x.edu.cn')).toBe('')
  })

  it('账号与密码遵守长度与字符规则', () => {
    expect(validateField({ key: 'u', label: '登录账号', format: 'username' }, 'ab')).toContain(
      '至少 3',
    )
    expect(validateField({ key: 'u', label: '登录账号', format: 'username' }, 'admin_01')).toBe('')
    expect(validateField({ key: 'p', label: '初始密码', type: 'password' }, '12345678')).toContain(
      '字母与数字',
    )
    expect(validateField({ key: 'p', label: '初始密码', type: 'password' }, 'Admin@12345')).toBe('')
  })

  it('数值遵守上下限与整数约束', () => {
    const zoom: FieldSpec = { key: 'zoom', label: '缩放级别', type: 'number', min: 3, max: 20, integer: true }
    expect(validateField(zoom, 2)).toContain('不能小于 3')
    expect(validateField(zoom, 21)).toContain('不能大于 20')
    expect(validateField(zoom, 12.5)).toContain('必须是整数')
    expect(validateField(zoom, 12)).toBe('')
  })

  it('经纬度限制在中国范围内', () => {
    expect(validateField({ key: 'lng', label: '经度', format: 'longitude' }, 200)).toContain('经度')
    expect(validateField({ key: 'lng', label: '经度', format: 'longitude' }, 118.6)).toBe('')
    expect(validateField({ key: 'lat', label: '纬度', format: 'latitude' }, 1)).toContain('纬度')
    expect(validateField({ key: 'lat', label: '纬度', format: 'latitude' }, 24.87)).toBe('')
  })

  it('文本长度：显式上限优先，未声明按控件类型兜底', () => {
    expect(fieldMaxLength({ key: 'a', label: 'A', type: 'text' })).toBe(120)
    expect(fieldMaxLength({ key: 'a', label: 'A', type: 'textarea' })).toBe(5000)
    const title: FieldSpec = { key: 'title', label: '标题', maxLength: 10 }
    expect(validateField(title, 'x'.repeat(11))).toBe('标题不能超过 10 个字符')
    expect(validateField(title, '迎新公告')).toBe('')
  })

  it('自定义正则生效并回落到 patternMessage', () => {
    const code: FieldSpec = {
      key: 'code',
      label: '流程编码',
      pattern: '^[a-z0-9-]+$',
      patternMessage: '只能用小写字母、数字和短横线',
    }
    expect(validateField(code, 'freshman-2027')).toBe('')
    expect(validateField(code, 'Freshman 2027')).toBe('只能用小写字母、数字和短横线')
  })

  it('日期必须是真实存在的日期', () => {
    const day: FieldSpec = { key: 'd', label: '报到日期', type: 'date' }
    expect(validateField(day, '2026-02-30')).toContain('有效日期')
    expect(validateField(day, '2026-09-01')).toBe('')
  })

  it('validateFields 汇总所有出错字段', () => {
    const fields: FieldSpec[] = [
      { key: 'name', label: '名称', required: true },
      { key: 'phone', label: '手机号', format: 'mobile' },
      { key: 'ok', label: '说明' },
    ]
    const errors = validateFields(fields, { name: '', phone: '123', ok: '正常' })
    expect(Object.keys(errors).sort()).toEqual(['name', 'phone'])
  })
})

describe('共享校验工具', () => {
  it('手机号规范化会去掉分隔符并转半角', () => {
    expect(normalizeMobile('１３８-００１３－８０００')).toBe('13800138000')
    expect(isMobile('138 0013 8000')).toBe(true)
    expect(isMobile('1380013800')).toBe(false)
  })

  it('密码强度与后端规则一致', () => {
    expect(passwordProblem('1234567')).toContain('不得少于')
    expect(passwordProblem('12345678')).toContain('字母与数字')
    expect(passwordProblem('abcdefgh')).toContain('字母与数字')
    expect(passwordProblem('abcd1234')).toBe('')
  })
})
