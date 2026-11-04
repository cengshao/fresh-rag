import { describe, expect, it } from 'vitest'
import { nodeHasMaterials, shouldShowNodeReview } from './review'

const materialSpec = [{ key: 'admission', label: '录取通知书', required: true }]

describe('审核入口显示规则', () => {
  it('识别环节是否挂材料', () => {
    expect(nodeHasMaterials({ status: 'submitted', need_verify: true })).toBe(false)
    expect(
      nodeHasMaterials({
        status: 'submitted',
        need_verify: true,
        required_materials: materialSpec,
      }),
    ).toBe(true)
    expect(nodeHasMaterials({ status: 'submitted', need_verify: true, material_count: 1 })).toBe(true)
  })

  it('无材料环节在待核验时显示通过/驳回', () => {
    expect(
      shouldShowNodeReview({ status: 'submitted', need_verify: true }, {}, 'n1'),
    ).toBe(true)
  })

  it('有材料且还有待审材料时隐藏环节按钮，只走材料审核', () => {
    expect(
      shouldShowNodeReview(
        { status: 'submitted', need_verify: true, required_materials: materialSpec },
        { n1: 2 },
        'n1',
      ),
    ).toBe(false)
  })

  it('材料全部审完但环节仍待核验时保留兜底入口', () => {
    expect(
      shouldShowNodeReview(
        { status: 'submitted', need_verify: true, required_materials: materialSpec },
        {},
        'n1',
      ),
    ).toBe(true)
  })

  it('学生传过材料（模板未配必填）同样按材料审核处理', () => {
    expect(
      shouldShowNodeReview(
        { status: 'submitted', need_verify: true, material_count: 2 },
        { n1: 1 },
        'n1',
      ),
    ).toBe(false)
  })

  it('已完成或无需核验的环节不显示按钮', () => {
    expect(
      shouldShowNodeReview({ status: 'verified', need_verify: true }, {}, 'n1'),
    ).toBe(false)
    expect(
      shouldShowNodeReview({ status: 'submitted', need_verify: false }, {}, 'n1'),
    ).toBe(false)
  })
})
