import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('可访问性冒烟', () => {
  test('登录页无 serious/critical 违规', async ({ page }) => {
    await page.goto('/#/login')
    await page.waitForSelector('input[type="password"]')
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()
    const serious = results.violations.filter(
      (item) => item.impact === 'serious' || item.impact === 'critical',
    )
    expect(serious, JSON.stringify(serious, null, 2)).toEqual([])
  })
})
