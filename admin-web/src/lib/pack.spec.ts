import { describe, expect, it } from 'vitest'
import {
  createdAdmins,
  hasWarnings,
  PACK_STATUS_LABEL,
  sectionText,
  summarizeImport,
  summarizeSections,
  validationHint,
  type PackImportResponse,
  type PackResult,
} from './pack'

function makeResult(overrides: Partial<PackResult> = {}): PackResult {
  return {
    code: 'QZTC',
    name: '泉州师范学院',
    status: 'created',
    sections: {},
    errors: [],
    school_id: 'school-1',
    admin: null,
    ...overrides,
  }
}

function makeResponse(results: PackResult[]): PackImportResponse {
  return { dry_run: false, files: 3, packages: results.length, results }
}

describe('summarizeSections', () => {
  it('累加各段落的增删改', () => {
    const totals = summarizeSections({
      departments: { created: 3, updated: 0, skipped: 0, failed: 0, note: '' },
      map: { created: 2, updated: 1, skipped: 0, failed: 0, note: '' },
    })
    expect(totals).toEqual({ created: 5, updated: 1, skipped: 0, failed: 0 })
  })

  it('空段落返回全零', () => {
    expect(summarizeSections({})).toEqual({ created: 0, updated: 0, skipped: 0, failed: 0 })
  })
})

describe('summarizeImport', () => {
  it('失败的学校整体计一次失败', () => {
    const totals = summarizeImport(
      makeResponse([
        makeResult({
          sections: { school: { created: 1, updated: 0, skipped: 0, failed: 0, note: '' } },
        }),
        makeResult({ code: 'BAD', status: 'failed', sections: {} }),
      ]),
    )
    expect(totals.created).toBe(1)
    expect(totals.failed).toBe(1)
  })

  it('空响应不报错', () => {
    expect(summarizeImport(null)).toEqual({ created: 0, updated: 0, skipped: 0, failed: 0 })
  })
})

describe('createdAdmins', () => {
  it('只返回真正创建了管理员的学校', () => {
    const admins = createdAdmins(
      makeResponse([
        makeResult({ admin: { username: 'qztc_admin', password: 'Qztc@12345', generated: false } }),
        makeResult({ code: 'USC', admin: null }),
      ]),
    )
    expect(admins).toHaveLength(1)
    expect(admins[0]).toMatchObject({ code: 'QZTC', username: 'qztc_admin' })
  })
})

describe('sectionText', () => {
  it('按 + ~ = - 的顺序输出', () => {
    expect(sectionText({ created: 3, updated: 1, skipped: 2, failed: 1, note: '' })).toBe(
      '+3 / ~1 / =2 / -1',
    )
  })

  it('全零时返回空串', () => {
    expect(sectionText({ created: 0, updated: 0, skipped: 0, failed: 0, note: '' })).toBe('')
    expect(sectionText(undefined)).toBe('')
  })
})

describe('validationHint / hasWarnings', () => {
  it('失败时优先展示第一条错误', () => {
    const item = makeResult({ status: 'failed', errors: ['campus: 经度越界'] })
    expect(validationHint(item)).toBe('campus: 经度越界')
    expect(hasWarnings(item)).toBe(true)
  })

  it('校验通过时带上待确认项数量', () => {
    const item = makeResult({
      sections: { validate: { created: 0, updated: 0, skipped: 0, failed: 0, note: '2 项待确认' } },
    })
    expect(validationHint(item)).toContain('2 项待确认')
    expect(hasWarnings(item)).toBe(false)
  })

  it('状态文案齐全', () => {
    expect(PACK_STATUS_LABEL.created).toBe('新建')
    expect(PACK_STATUS_LABEL.failed).toBe('失败')
  })
})
