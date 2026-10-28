import { expect, test, type APIRequestContext } from '@playwright/test'

import { FIXTURES, assertClean, snap, watchPage } from './helpers'

const API = 'http://127.0.0.1:8000/api/v1'
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)

async function studentToken(request: APIRequestContext): Promise<string> {
  const res = await request.post(`${API}/student/auth/login`, {
    data: {
      school_id: FIXTURES.school_id,
      student_no: FIXTURES.student_no,
      password: FIXTURES.student_password,
      consent: true,
    },
  })
  expect(res.ok()).toBeTruthy()
  return (await res.json()).access_token
}

async function adminToken(request: APIRequestContext): Promise<string> {
  const res = await request.post(`${API}/admin/auth/login`, {
    data: { username: 'admin', password: 'Admin@12345' },
  })
  expect(res.ok()).toBeTruthy()
  return (await res.json()).access_token
}

async function prepareCheckin(request: APIRequestContext): Promise<void> {
  const sh = { Authorization: `Bearer ${await studentToken(request)}` }
  const ah = {
    Authorization: `Bearer ${await adminToken(request)}`,
    'X-School-Id': FIXTURES.school_id,
  }

  const flow = await (await request.get(`${API}/student/flow`, { headers: sh })).json()
  const material = flow.items.find((item: { code: string }) => item.code === 'material')
  expect(material).toBeTruthy()

  for (const item of material.required_materials) {
    const uploaded = await request.post(
      `${API}/student/flow/${material.node_id}/materials`,
      {
        headers: sh,
        multipart: {
          material_key: item.key,
          label: item.label,
          file: { name: `${item.key}.png`, mimeType: 'image/png', buffer: PNG },
        },
      },
    )
    if (!uploaded.ok()) {
      throw new Error(`上传失败 ${uploaded.status()} ${await uploaded.text()}`)
    }
  }

  const submitted = await request.post(`${API}/student/flow/${material.node_id}/submit`, {
    headers: sh,
    data: { form_data: {} },
  })
  if (!submitted.ok()) {
    throw new Error(`提交失败 ${submitted.status()} ${await submitted.text()}`)
  }

  const pending = await (
    await request.get(`${API}/admin/students/pending/reviews`, { headers: ah })
  ).json()
  for (const row of (pending.materials || []).slice(0, 2)) {
    const id = row.material_id || row.id
    const reviewed = await request.post(`${API}/admin/students/materials/${id}/review`, {
      headers: ah,
      data: { status: 'approved', comment: 'UI 评审通过' },
    })
    expect(reviewed.ok()).toBeTruthy()
  }
  const node = (pending.nodes || []).find(
    (row: { node_id: string }) => row.node_id === material.node_id,
  )
  if (node) {
    const found = await (
      await request.get(`${API}/admin/students?q=${FIXTURES.student_no}`, { headers: ah })
    ).json()
    const sid = found.items[0].id
    const verified = await request.post(
      `${API}/admin/students/${sid}/nodes/${node.node_id}/review`,
      { headers: ah, data: { status: 'verified', reason: '' } },
    )
    expect(verified.ok()).toBeTruthy()
  }
}

test.describe('管理端现场核销', () => {
  test('扫码/学号查询 → 核验环节', async ({ page, request }) => {
    await prepareCheckin(request)
    const issues = watchPage(page)

    await page.goto('/#/checkin')
    await page.waitForTimeout(800)
    await page.getByPlaceholder('输入学号，或粘贴报到码').fill(FIXTURES.student_no)
    await page.getByRole('button', { name: '查询', exact: true }).click()

    await expect(page.getByText('陈知遥').first()).toBeVisible({ timeout: 15_000 })
    await snap(page, 'admin-checkin-resolved')

    const buttons = page.getByRole('button', { name: '核验', exact: true })
    const count = await buttons.count()
    let clicked = false
    for (let i = 0; i < count; i += 1) {
      if (await buttons.nth(i).isEnabled()) {
        await buttons.nth(i).click()
        clicked = true
        break
      }
    }
    expect(clicked, '应至少有一个可核验环节').toBeTruthy()

    await page.waitForTimeout(1500)
    await snap(page, 'admin-checkin-confirmed')
    assertClean(issues, '管理端现场核销')
  })
})
