import { expect, test } from '@playwright/test'

import { assertClean, snap, watchPage } from './helpers'

const PAGES: Array<[string, string]> = [
  ['platform', '/platform'],
  ['schools', '/schools'],
  ['dashboard', '/'],
  ['checkin', '/checkin'],
  ['dorm', '/dorm'],
  ['messages', '/messages'],
  ['requests', '/requests'],
  ['reports', '/reports'],
  ['school', '/school'],
  ['org', '/org'],
  ['flows', '/flows'],
  ['map', '/map'],
  ['knowledge', '/knowledge'],
  ['students', '/students'],
  ['notices', '/notices'],
  ['system', '/system'],
  ['board', '/board'],
]

test.describe('管理端全部页面', () => {
  for (const [name, route] of PAGES) {
    test(`页面 ${name}`, async ({ page }) => {
      const issues = watchPage(page)
      await page.goto(`/#${route}`)
      await page.waitForLoadState('domcontentloaded')
      await page.waitForTimeout(1200)

      expect(page.url()).not.toContain('#/login')
      const text = (await page.locator('#app').innerText()).trim()
      expect(text.length).toBeGreaterThan(10)

      await snap(page, `admin-${name}`)
      assertClean(issues, `管理端 ${name}`)
    })
  }

  test('页面 flow-editor（动态模板）', async ({ page, request }) => {
    const login = await request.post('http://127.0.0.1:8000/api/v1/admin/auth/login', {
      data: { username: 'admin', password: 'Admin@12345' },
    })
    const token = (await login.json()).access_token
    const schools = await request.get('http://127.0.0.1:8000/api/v1/admin/schools', {
      headers: { Authorization: `Bearer ${token}` },
    })
    const schoolId = (await schools.json()).find((s: { code: string }) => s.code === 'QZTC').id
    const templates = await request.get(
      'http://127.0.0.1:8000/api/v1/admin/flow/templates',
      {
        headers: { Authorization: `Bearer ${token}`, 'X-School-Id': schoolId },
      },
    )
    const first = (await templates.json()).items?.[0]
    test.skip(!first, '没有流程模板')

    const issues = watchPage(page)
    await page.goto(`/#/flows/${first.id}`)
    await page.waitForLoadState('domcontentloaded')
    await page.waitForTimeout(1200)
    expect(page.url()).toContain(`#/flows/${first.id}`)
    await snap(page, 'admin-flow-editor')
    assertClean(issues, '管理端流程编排')
  })
})
