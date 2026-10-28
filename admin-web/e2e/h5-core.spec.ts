import { expect, test } from '@playwright/test'

import { assertClean, snap, watchPage } from './helpers'

test.describe('H5 核心交互', () => {
  test('AI 助手流式问答', async ({ page }) => {
    const issues = watchPage(page)
    await page.goto('/m/#/chat')
    await page.waitForTimeout(1000)

    const input = page.getByPlaceholder('输入你的问题，例如：学费怎么交')
    await input.fill('报到需要带哪些材料？')
    await input.press('Enter')

    // 反馈按钮只在回答结束后出现，用它判断流式会话确实完成
    await expect(page.getByText('没帮助').first()).toBeVisible({ timeout: 60_000 })
    await snap(page, 'h5-chat-answered')
    assertClean(issues, 'H5 AI 助手')
  })
})
