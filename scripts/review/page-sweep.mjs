/**
 * 全站逐页走查脚本（只读，不写业务数据）。
 *
 * 目的：给每个页面采集可判定的客观信号——
 *   1) 最终 URL（登录/改密/权限重定向是否正确）
 *   2) 控制台 error 与 pageerror
 *   3) HTTP >= 400 的接口响应
 *   4) 横向溢出（响应式）
 *   5) 正文长度（判断是否白屏/未渲染）
 *   6) 截图（人工复核视觉）
 *
 * 用法：
 *   node scripts/review/page-sweep.mjs
 *   ADMIN_BASE=http://127.0.0.1:5173 H5_BASE=http://127.0.0.1:5174 node scripts/review/page-sweep.mjs
 */

import fs from 'node:fs/promises'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

// Playwright 只装在 admin-web 下，这里按该包的依赖解析，避免为脚本再装一份
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const requireFromAdmin = createRequire(path.join(ROOT, 'admin-web', 'package.json'))
const { chromium } = requireFromAdmin('@playwright/test')

const API = process.env.API_BASE || 'http://127.0.0.1:8000/api/v1'
const ADMIN_BASE = process.env.ADMIN_BASE || 'http://127.0.0.1:5173'
const H5_BASE = process.env.H5_BASE || 'http://127.0.0.1:5174'
const OUT = process.env.OUT_DIR || path.resolve('results', 'review-20261116')

const ADMIN_ROUTES = [
  ['平台总览', '/#/platform'],
  ['学校管理', '/#/schools'],
  ['数据概览', '/#/'],
  ['学校信息', '/#/school'],
  ['组织架构', '/#/org'],
  ['迎新流程', '/#/flows'],
  ['校园地图', '/#/map'],
  ['知识库', '/#/knowledge'],
  ['新生管理', '/#/students'],
  ['公告与FAQ', '/#/notices'],
  ['扫码核销', '/#/checkin'],
  ['宿舍床位', '/#/dorm'],
  ['消息与催办', '/#/messages'],
  ['申请与接站', '/#/requests'],
  ['报表与预警', '/#/reports'],
  ['账号权限', '/#/system'],
  ['回收站', '/#/recycle'],
  ['现场大屏', '/#/board'],
]

const H5_ROUTES = [
  ['报到首页', '/#/'],
  ['报到流程', '/#/flow'],
  ['AI 助手', '/#/chat'],
  ['消息中心', '/#/messages'],
  ['校园地图', '/#/map'],
  ['我的', '/#/me'],
  ['通知公告', '/#/notices'],
  ['电子报到单', '/#/checkin-code'],
  ['选择床位', '/#/dorm'],
  ['到站登记', '/#/arrival'],
  ['绿色通道', '/#/request'],
]

async function json(url, init) {
  const res = await fetch(url, init)
  const text = await res.text()
  let body = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = text
  }
  return { status: res.status, body }
}

async function collect(page, base, route, name, viewportLabel, shots) {
  const consoleErrors = []
  const pageErrors = []
  const failed = []

  const onConsole = (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text().slice(0, 300))
  }
  const onPageError = (err) => pageErrors.push(String(err).slice(0, 300))
  const onResponse = (res) => {
    const status = res.status()
    if (status >= 400) failed.push(`${status} ${new URL(res.url()).pathname}`)
  }

  page.on('console', onConsole)
  page.on('pageerror', onPageError)
  page.on('response', onResponse)

  const started = Date.now()
  let navError = ''
  try {
    await page.goto(base + route, { waitUntil: 'domcontentloaded', timeout: 30_000 })
    await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {})
    await page.waitForTimeout(1200)
  } catch (err) {
    navError = String(err).slice(0, 200)
  }

  const metrics = await page.evaluate(() => {
    const doc = document.documentElement
    return {
      url: location.hash || location.pathname,
      title: document.title,
      textLength: (document.body.innerText || '').trim().length,
      scrollWidth: doc.scrollWidth,
      clientWidth: doc.clientWidth,
      bodyText: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 160),
    }
  }).catch(() => ({ url: '', title: '', textLength: 0, scrollWidth: 0, clientWidth: 0, bodyText: '' }))

  const shot = path.join(OUT, `${viewportLabel}-${name}.png`)
  await page.screenshot({ path: shot, fullPage: false }).catch(() => {})
  shots.push(shot)

  page.off('console', onConsole)
  page.off('pageerror', onPageError)
  page.off('response', onResponse)

  return {
    name,
    route,
    url: metrics.url,
    title: metrics.title,
    textLength: metrics.textLength,
    blank: metrics.textLength < 40,
    stuckLoading: /加载中|正在加载|加载失败/.test(metrics.bodyText),
    overflowPx: Math.max(0, metrics.scrollWidth - metrics.clientWidth),
    ms: Date.now() - started,
    navError,
    consoleErrors: [...new Set(consoleErrors)].slice(0, 5),
    pageErrors: [...new Set(pageErrors)].slice(0, 5),
    failed: [...new Set(failed)].slice(0, 8),
    bodyText: metrics.bodyText,
    shot,
  }
}

async function main() {
  await fs.mkdir(OUT, { recursive: true })
  const shots = []
  const report = { generatedAt: new Date().toISOString(), admin: [], h5: [], meta: {} }

  const adminLogin = await json(`${API}/admin/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'Admin@12345' }),
  })
  if (adminLogin.status !== 200) throw new Error(`管理员登录失败 ${adminLogin.status}`)
  const adminToken = adminLogin.body.access_token
  const adminHeaders = { Authorization: `Bearer ${adminToken}` }

  const schools = await json(`${API}/public/schools`)
  const qztc = (schools.body || []).find((s) => s.code === 'QZTC')
  const fjut = (schools.body || []).find((s) => s.code === 'FJUT')
  report.meta.adminSchool = qztc ? { id: qztc.id, name: qztc.name } : null
  const schoolId = qztc?.id || ''
  const tenantHeaders = { ...adminHeaders, 'X-School-Id': schoolId }

  // 流程编辑器需要真实 id
  const flows = await json(`${API}/admin/flow/templates`, { headers: tenantHeaders })
  const flowId = Array.isArray(flows.body) ? flows.body[0]?.id : flows.body?.items?.[0]?.id
  report.meta.flowId = flowId || null

  const browser = await chromium.launch()

  /* ---------------- 管理端（桌面 1440×900） ---------------- */
  const adminCtx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
  })
  await adminCtx.addInitScript(
    ([token, sid]) => {
      localStorage.setItem('fresh_admin_token', token)
      if (sid) localStorage.setItem('fresh_admin_school', sid)
    },
    [adminToken, schoolId],
  )
  const adminPage = await adminCtx.newPage()
  const adminRoutes = [...ADMIN_ROUTES]
  if (flowId) adminRoutes.splice(6, 0, ['流程编排', `/#/flows/${flowId}`])
  for (const [name, route] of adminRoutes) {
    report.admin.push(await collect(adminPage, ADMIN_BASE, route, name, 'admin-1440', shots))
  }
  await adminCtx.close()

  /* ---------------- 管理端（窄屏 1024×768，检查响应式） ---------------- */
  const narrowCtx = await browser.newContext({
    viewport: { width: 1024, height: 768 },
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
  })
  await narrowCtx.addInitScript(
    ([token, sid]) => {
      localStorage.setItem('fresh_admin_token', token)
      if (sid) localStorage.setItem('fresh_admin_school', sid)
    },
    [adminToken, schoolId],
  )
  const narrowPage = await narrowCtx.newPage()
  report.meta.narrow = []
  for (const [name, route] of adminRoutes.slice(0, 8)) {
    const r = await collect(narrowPage, ADMIN_BASE, route, name, 'admin-1024', shots)
    report.meta.narrow.push({ name, overflowPx: r.overflowPx, blank: r.blank, failed: r.failed })
  }
  await narrowCtx.close()

  /* ---------------- 学生端（390×844） ---------------- */
  const studentLogin = await json(`${API}/student/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      school_id: fjut?.id || '',
      student_no: '2026110001',
      password: 'MockPass2026',
      consent: true,
    }),
  })
  report.meta.studentLogin = { status: studentLogin.status, detail: studentLogin.body?.detail || '' }
  if (studentLogin.status !== 200) {
    // 退而求其次：任取一所学校中已激活的学生无法猜测密码，这里直接终止 H5 部分
    report.meta.h5Skipped = '学生登录失败，H5 走查未执行'
  } else {
    const studentToken = studentLogin.body.access_token
    const h5Ctx = await browser.newContext({
      viewport: { width: 390, height: 844 },
      deviceScaleFactor: 2,
      isMobile: true,
      hasTouch: true,
      locale: 'zh-CN',
      timezoneId: 'Asia/Shanghai',
    })
    await h5Ctx.addInitScript((token) => {
      localStorage.setItem('fresh_student_token', token)
    }, studentToken)
    const h5Page = await h5Ctx.newPage()
    for (const [name, route] of H5_ROUTES) {
      report.h5.push(await collect(h5Page, H5_BASE, route, name, 'h5-390', shots))
    }
    await h5Ctx.close()
  }

  await browser.close()
  await fs.writeFile(path.join(OUT, 'sweep.json'), JSON.stringify(report, null, 2), 'utf8')

  const noisy = (r) =>
    r.blank || r.stuckLoading || r.overflowPx > 2 || r.failed.length || r.pageErrors.length || r.consoleErrors.length
  console.log(`\n=== 管理端 ${report.admin.length} 页 ===`)
  for (const r of report.admin) {
    console.log(
      `${noisy(r) ? '!' : ' '} ${r.name.padEnd(8)} ${String(r.ms).padStart(5)}ms 溢出${String(r.overflowPx).padStart(3)}px ` +
        `文本${String(r.textLength).padStart(5)} ${r.url}` +
        (r.failed.length ? ` 4xx:${r.failed.join(',')}` : '') +
        (r.consoleErrors.length ? ` console:${r.consoleErrors.length}` : '') +
        (r.pageErrors.length ? ` pageerror:${r.pageErrors[0]}` : ''),
    )
  }
  console.log(`\n=== 学生端 ${report.h5.length} 页 ===`)
  for (const r of report.h5) {
    console.log(
      `${noisy(r) ? '!' : ' '} ${r.name.padEnd(8)} ${String(r.ms).padStart(5)}ms 溢出${String(r.overflowPx).padStart(3)}px ` +
        `文本${String(r.textLength).padStart(5)} ${r.url}` +
        (r.failed.length ? ` 4xx:${r.failed.join(',')}` : '') +
        (r.consoleErrors.length ? ` console:${r.consoleErrors.length}` : '') +
        (r.pageErrors.length ? ` pageerror:${r.pageErrors[0]}` : ''),
    )
  }
  if (report.meta.h5Skipped) console.log(`\n! ${report.meta.h5Skipped}`)
  console.log(`\n结果：${path.join(OUT, 'sweep.json')}`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
