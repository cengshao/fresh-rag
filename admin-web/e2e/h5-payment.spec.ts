import { expect, test } from '@playwright/test'

import { assertClean, watchPage } from './helpers'

/**
 * 缴费主链路：进入缴费环节 → 看明细 → 确认 → 支付成功。
 *
 * 这一条覆盖的是「前端改了但后端没接通」这类只有浏览器能发现的问题：
 * 金额取错字段、确认层弹不出来、支付后进度不刷新。
 */
test.describe('H5 缴费', () => {
  test('查明细 → 确认 → 支付成功', async ({ page }) => {
    const issues = watchPage(page)

    await page.goto('/m/#/flow')
    await page.waitForLoadState('domcontentloaded')
    await page.waitForTimeout(800)

    const entry = page.getByText('费用缴纳', { exact: false }).first()
    await expect(entry).toBeVisible({ timeout: 10_000 })
    await entry.click()

    await expect(page.getByText('应缴金额')).toBeVisible({ timeout: 10_000 })

    const payButton = page.getByRole('button', { name: /去缴费/ })
    const payable = await payButton.isVisible().catch(() => false)
    test.skip(!payable, '该新生的缴费环节已完成或未配置金额，跳过支付链路')

    await payButton.click()

    // 确认层必须出现，且带分项或合计
    await expect(page.getByText('确认缴费')).toBeVisible({ timeout: 10_000 })
    await expect(page.getByText('合计')).toBeVisible()

    await page.getByRole('button', { name: '确认支付' }).click()

    // 支付成功后回到详情页，节点变已完成
    await expect(page.getByText(/缴费成功|该环节已完成/)).toBeVisible({ timeout: 20_000 })

    assertClean(issues, 'H5 缴费')
  })
})
