import { expect, test } from '@playwright/test'

import { FIXTURES, assertClean, snap, watchPage } from './helpers'

const PAGES: Array<[string, string]> = [
  ['home', '/m/#/'],
  ['flow', '/m/#/flow'],
  ['chat', '/m/#/chat'],
  ['messages', '/m/#/messages'],
  ['map', '/m/#/map'],
  ['me', '/m/#/me'],
  ['checkin-code', '/m/#/checkin-code'],
  ['dorm', '/m/#/dorm'],
  ['arrival', '/m/#/arrival'],
  ['request', '/m/#/request'],
  ['notices', '/m/#/notices'],
]

test.describe('H5 全部页面', () => {
  for (const [name, route] of PAGES) {
    test(`页面 ${name}`, async ({ page }) => {
      const issues = watchPage(page)
      await page.goto(route)
      await page.waitForLoadState('domcontentloaded')
      await page.waitForTimeout(1200)

      expect(page.url()).not.toContain('#/login')
      const text = (await page.locator('#app').innerText()).trim()
      expect(text.length).toBeGreaterThan(5)

      await snap(page, `h5-${name}`)
      assertClean(issues, `H5 ${name}`)
    })
  }

  test('页面 node（动态环节）', async ({ page, request }) => {
    const login = await request.post('http://127.0.0.1:8000/api/v1/student/auth/login', {
      data: {
        school_id: FIXTURES.school_id,
        student_no: FIXTURES.student_no,
        password: FIXTURES.student_password,
        consent: true,
      },
    })
    const token = (await login.json()).access_token
    const flow = await request.get('http://127.0.0.1:8000/api/v1/student/flow', {
      headers: { Authorization: `Bearer ${token}` },
    })
    const node = (await flow.json()).items?.[0]
    test.skip(!node, '没有流程节点')

    const issues = watchPage(page)
    await page.goto(`/m/#/flow/${node.node_id}`)
    await page.waitForLoadState('domcontentloaded')
    await page.waitForTimeout(1200)
    expect(page.url()).toContain(`/flow/${node.node_id}`)
    await snap(page, 'h5-node')
    assertClean(issues, 'H5 环节详情')
  })
})
