import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'

const require = createRequire(path.join('D:/桌面/高校迎新/admin-web/package.json'))
const { chromium, request } = require('@playwright/test')

const ROOT = 'D:/桌面/高校迎新'
const API = 'http://127.0.0.1:8000/api/v1'
const ADMIN = 'http://127.0.0.1:5173'
const H5 = 'http://127.0.0.1:5174/m'
const RAW = path.join(ROOT, 'results/video-20261031/raw')

fs.mkdirSync(RAW, { recursive: true })

async function login() {
  const api = await request.newContext()
  const admin = await (
    await api.post(`${API}/admin/auth/login`, {
      data: { username: 'admin', password: 'Admin@12345' },
    })
  ).json()
  const schools = await (
    await api.get(`${API}/admin/schools`, {
      headers: { Authorization: `Bearer ${admin.access_token}` },
    })
  ).json()
  const school = schools.find((s) => s.code === 'FJUT') || schools[0]
  const student = await (
    await api.post(`${API}/student/auth/login`, {
      data: {
        school_id: school.id,
        student_no: '2026110001',
        password: 'MockPass2026',
        consent: true,
      },
    })
  ).json()
  await api.dispose()
  return { admin, student, school, schools }
}

async function record(name, viewport, fn, videoSize = viewport) {
  const { admin, student, school } = await login()
  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport,
    deviceScaleFactor: 1,
    recordVideo: { dir: RAW, size: videoSize },
  })
  await context.addInitScript(
    ({ admin, student, schoolId }) => {
      try {
        localStorage.setItem('fresh_admin_token', admin.access_token)
        localStorage.setItem('fresh_admin_refresh', admin.refresh_token || '')
        localStorage.setItem('fresh_admin_school', schoolId)
        localStorage.setItem('fresh_student_token', student.access_token)
        localStorage.setItem('fresh_student_refresh', student.refresh_token || '')
        localStorage.setItem('fresh_student_school', schoolId)
      } catch {
        /* about:blank */
      }
    },
    { admin, student, schoolId: school.id },
  )
  const page = await context.newPage()
  try {
    await fn(page)
  } finally {
    const video = page.video()
    await context.close()
    await browser.close()
    if (video) {
      const src = await video.path()
      const dst = path.join(RAW, `${name}.webm`)
      fs.rmSync(dst, { force: true })
      fs.renameSync(src, dst)
      console.log(`${name} -> ${dst}`)
    }
  }
}

const A = { width: 1920, height: 1080 }
const M = { width: 480, height: 960 }
const M_VIDEO = { width: 960, height: 1920 }

await record('admin-overview', A, async (page) => {
  await page.goto(`${ADMIN}/#/`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2500)
  await page.mouse.move(900, 360)
  await page.waitForTimeout(1800)
  await page.mouse.wheel(0, 180)
  await page.waitForTimeout(1500)
  await page.mouse.move(1200, 520)
  await page.waitForTimeout(18000)
})

await record('admin-knowledge', A, async (page) => {
  await page.goto(`${ADMIN}/#/knowledge`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2800)
  const doc = page.locator('text=新生报到指南').first()
  if (await doc.count()) await doc.hover().catch(() => {})
  await page.waitForTimeout(1800)
  await page.mouse.wheel(0, 260)
  await page.waitForTimeout(16000)
})

await record('admin-chunks', A, async (page) => {
  await page.goto(`${ADMIN}/#/knowledge`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2200)
  const btn = page.getByTitle('查看文档分段').first()
  if (await btn.count()) {
    await btn.click()
    await page.waitForTimeout(2200)
    const modal = page.locator('.max-h-\\[60vh\\]')
    if (await modal.count()) await modal.first().hover()
    await page.mouse.wheel(0, 320)
    await page.waitForTimeout(16000)
  } else {
    await page.waitForTimeout(18000)
  }
})

await record('admin-test', A, async (page) => {
  await page.goto(`${ADMIN}/#/knowledge`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2200)
  const input = page.getByPlaceholder('输入新生可能提出的问题…')
  if (await input.count()) {
    await input.fill('报到需要带哪些材料？')
    await input.press('Enter')
    await page.waitForTimeout(22000)
    const hits = page.getByRole('button', { name: '匹配到的资料' })
    if (await hits.count()) {
      await hits.click()
      await page.waitForTimeout(4000)
    }
  } else {
    await page.waitForTimeout(18000)
  }
})

await record('h5-home', M, async (page) => {
  await page.goto(`${H5}/#/`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2200)
  await page.mouse.wheel(0, 180)
  await page.waitForTimeout(12000)
}, M_VIDEO)

async function ask(page, text) {
  const input = page.getByPlaceholder('输入你的问题，例如：学费怎么交')
  await input.fill(text)
  await page.getByLabel('发送').click()
}

await record('h5-single', M, async (page) => {
  await page.goto(`${H5}/#/chat`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1800)
  await ask(page, '报到需要带哪些材料？')
  await page.waitForTimeout(18000)
  const cite = page.getByText(/条来源/).last()
  if (await cite.count()) {
    await cite.click()
    await page.waitForTimeout(5000)
  }
}, M_VIDEO)

await record('h5-multi', M, async (page) => {
  await page.goto(`${H5}/#/chat`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1800)
  await ask(page, '报到需要带哪些材料？')
  await page.waitForTimeout(13000)
  await ask(page, '如果身份证丢了还能报到吗？')
  await page.waitForTimeout(15000)
}, M_VIDEO)

await record('h5-abstain', M, async (page) => {
  await page.goto(`${H5}/#/chat`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1800)
  await ask(page, '学校附近哪家火锅最好吃？')
  await page.waitForTimeout(22000)
}, M_VIDEO)
