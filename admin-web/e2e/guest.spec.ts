import { expect, test } from '@playwright/test'

import { FIXTURES, snap, watchPage } from './helpers'

const ADMIN = 'http://127.0.0.1:5173'
const H5 = 'http://127.0.0.1:5174'

async function pickSchool(page: import('@playwright/test').Page): Promise<void> {
  await page.getByText(/请选择(你就读的)?学校|泉州师范学院/).first().click()
  await page.getByText(FIXTURES.school_name, { exact: false }).first().click()
}

test.describe('未登录流程', () => {
  test('管理端首次登录强制改密', async ({ page }) => {
    const issues = watchPage(page)
    await page.goto(`${ADMIN}/#/login`)
    await page.getByPlaceholder('请输入管理员账号').fill(FIXTURES.admin_username)
    await page.getByPlaceholder('请输入登录密码').fill(FIXTURES.admin_password)
    await page.getByRole('button', { name: /登录管理后台/ }).click()

    await expect(page).toHaveURL(/#\/password/, { timeout: 15_000 })
    await snap(page, 'guest-admin-password')

    const inputs = page.locator('input[type="password"]')
    await expect(inputs).toHaveCount(3)
    await inputs.nth(0).fill(FIXTURES.admin_password)
    await inputs.nth(1).fill(FIXTURES.admin_new_password)
    await inputs.nth(2).fill(FIXTURES.admin_new_password)
    await page.getByRole('button', { name: /保存并重新登录/ }).click()

    await expect(page).toHaveURL(/#\/login/, { timeout: 15_000 })
    await page.getByPlaceholder('请输入管理员账号').fill(FIXTURES.admin_username)
    await page.getByPlaceholder('请输入登录密码').fill(FIXTURES.admin_new_password)
    await page.getByRole('button', { name: /登录管理后台/ }).click()
    await expect(page).not.toHaveURL(/#\/password/, { timeout: 15_000 })

    // 未改密时后台会主动请求校区并收到 403，这是预期的门禁行为；
    // 这里只要求没有未捕获异常和 5xx。
    expect(issues.errors.filter((item) => item.includes('pageerror'))).toEqual([])
    expect(issues.serverErrors).toEqual([])
  })

  test('H5 名单激活', async ({ page }) => {
    const issues = watchPage(page)
    await page.goto(`${H5}/m/#/activate`)
    await pickSchool(page)

    await page.getByPlaceholder('录取通知书上的学号').fill(FIXTURES.activate_no)
    await page.getByPlaceholder('与录取名单一致').fill(FIXTURES.activate_name)
    await page.getByPlaceholder('末位可能是 X').fill('011234')
    await page.getByPlaceholder('至少 8 位，含字母与数字').fill(FIXTURES.activate_password)
    await page.getByPlaceholder('再输入一次').fill(FIXTURES.activate_password)
    await page.locator('input[type="checkbox"]').check()
    await snap(page, 'guest-h5-activate-filled')
    await page.getByRole('button', { name: /激活并进入/ }).click()

    await expect(page).not.toHaveURL(/activate/, { timeout: 20_000 })
    expect(issues.errors).toEqual([])
  })

  test('H5 登录后强制改密', async ({ page }) => {
    const issues = watchPage(page)
    await page.goto(`${H5}/m/#/login`)
    await pickSchool(page)
    await page.getByPlaceholder('请输入录取通知书上的学号').fill(FIXTURES.password_student_no)
    await page.getByPlaceholder('请输入登录密码').fill(FIXTURES.password_student_password)
    await page.locator('input[type="checkbox"]').check()
    await page.getByRole('button', { name: /进入报到系统/ }).click()

    await expect(page).toHaveURL(/password/, { timeout: 20_000 })
    await page.getByPlaceholder('请输入当前密码').fill(FIXTURES.password_student_password)
    await page.getByPlaceholder('8 位以上，含字母与数字').fill('UiPwd@2026new')
    await page.getByPlaceholder('再次输入新密码').fill('UiPwd@2026new')
    await page.getByRole('button', { name: /保存并重新登录/ }).click()

    await expect(page).not.toHaveURL(/password/, { timeout: 20_000 })
    expect(issues.errors).toEqual([])
  })
})
