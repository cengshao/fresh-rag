/**
 * 交互与边界测试（只读优先，唯一写操作是创建/删除一个临时辅导员账号）。
 *
 * 覆盖：未登录跳转、权限守卫、表单校验、边界输入、空结果、接口故障降级、移动端窄屏。
 *
 * 用法：
 *   node scripts/review/interaction-tests.mjs
 * 前置：后端 8000、管理端 5173、H5 5174 已启动；临时账号由 REVIEW_USER 指定，
 *      不存在则跳过 RBAC 用例。
 */

import fs from 'node:fs/promises'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const requireFromAdmin = createRequire(path.join(ROOT, 'admin-web', 'package.json'))
const { chromium } = requireFromAdmin('@playwright/test')

const API = 'http://127.0.0.1:8000/api/v1'
const ADMIN = 'http://127.0.0.1:5173'
const H5 = 'http://127.0.0.1:5174'
const OUT = path.join(ROOT, 'results', 'review-20261116')

const REVIEW_USER = process.env.REVIEW_USER || 'review_probe2'
const REVIEW_PASS = process.env.REVIEW_PASS || 'Review@2026'
const NODE_ID = process.env.NODE_ID || '48ceda2f-ddc8-4a9c-a22c-df59c6db562c'

const results = []
function record(group, name, pass, detail) {
  results.push({ group, name, pass, detail: String(detail ?? '').slice(0, 400) })
  console.log(`${pass === true ? 'PASS' : pass === null ? 'SKIP' : 'FAIL'} [${group}] ${name} — ${detail ?? ''}`)
}

async function api(pathname, init = {}) {
  const res = await fetch(API + pathname, init)
  const text = await res.text()
  let body = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = text
  }
  return { status: res.status, body }
}

async function adminToken() {
  const r = await api('/admin/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'Admin@12345' }),
  })
  if (r.status !== 200) throw new Error('管理员登录失败')
  return r.body.access_token
}

async function studentToken() {
  const schools = await api('/public/schools')
  const fjut = schools.body.find((s) => s.code === 'FJUT')
  const r = await api('/student/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      school_id: fjut.id,
      student_no: '2026110001',
      password: 'MockPass2026',
      consent: true,
    }),
  })
  if (r.status !== 200) throw new Error(`学生登录失败 ${r.status}`)
  return r.body.access_token
}

async function main() {
  await fs.mkdir(OUT, { recursive: true })
  const token = await adminToken()
  const schools = await api('/public/schools')
  const qztc = schools.body.find((s) => s.code === 'QZTC')
  const browser = await chromium.launch()

  /* ============ 一、导航与权限守卫 ============ */
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const page = await ctx.newPage()
    await page.goto(`${ADMIN}/#/students`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(1200)
    const hash = await page.evaluate(() => location.hash)
    record('导航', '未登录访问受保护页跳登录并带 redirect', hash.startsWith('#/login') && hash.includes('redirect'), hash)

    await page.goto(`${ADMIN}/#/not-a-real-page`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(800)
    const hash404 = await page.evaluate(() => location.hash)
    record('导航', '未知路由回落登录', hash404.startsWith('#/login'), hash404)
    await ctx.close()
  }

  {
    // 平台超管未选学校：租户页应回平台总览
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    await ctx.addInitScript((t) => {
      localStorage.setItem('fresh_admin_token', t)
      localStorage.removeItem('fresh_admin_school')
    }, token)
    const page = await ctx.newPage()
    await page.goto(`${ADMIN}/#/students`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(1500)
    const hash = await page.evaluate(() => location.hash)
    record('权限', '平台超管未选校时租户页回平台总览', hash === '#/platform', hash)
    await ctx.close()
  }

  /* ============ 二、登录页表单 ============ */
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const page = await ctx.newPage()
    await page.goto(`${ADMIN}/#/login`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(800)
    await page.getByRole('button', { name: /登录管理后台/ }).click()
    await page.waitForTimeout(600)
    const emptyErr = await page.locator('.fld-error').first().textContent().catch(() => '')
    const emptyHash = await page.evaluate(() => location.hash)
    record('表单', '管理端登录空提交给出字段级提示且不跳转',
      Boolean(emptyErr && emptyErr.trim()) && emptyHash.includes('login'),
      `${(emptyErr || '').trim()} | ${emptyHash}`)

    await page.getByPlaceholder('请输入管理员账号').fill('review_probe_no_such_user')
    await page.getByPlaceholder('请输入登录密码').fill('Wrong@12345')
    await page.getByRole('button', { name: /登录管理后台/ }).click()
    await page.waitForTimeout(2000)
    const wrongErr = await page.locator('p.error').textContent().catch(() => '')
    const hash = await page.evaluate(() => location.hash)
    record('表单', '错误账号密码提示且停留登录页', Boolean(wrongErr) && hash.includes('login'), `${(wrongErr || '').trim()} | ${hash}`)
    await ctx.close()
  }

  /* ============ 三、RBAC（临时辅导员账号） ============ */
  {
    const login = await api('/admin/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: REVIEW_USER, password: REVIEW_PASS }),
    })
    if (login.status !== 200) {
      record('权限', '辅导员账号登录', null, `账号不可用（${login.status}），跳过 RBAC 用例`)
    } else {
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
      await ctx.addInitScript((t) => localStorage.setItem('fresh_admin_token', t), login.body.access_token)
      const page = await ctx.newPage()
      await page.goto(`${ADMIN}/#/students`, { waitUntil: 'domcontentloaded' })
      await page.waitForTimeout(1800)
      const body = await page.evaluate(() => document.body.innerText)
      record('权限', '辅导员可进「新生管理」', body.includes('新生'), await page.evaluate(() => location.hash))
      record('权限', '辅导员侧边栏无「账号权限」', !body.includes('账号权限'), body.includes('账号权限') ? '仍可见' : '已隐藏')

      await page.goto(`${ADMIN}/#/system`, { waitUntil: 'domcontentloaded' })
      await page.waitForTimeout(1500)
      const hash = await page.evaluate(() => location.hash)
      record('权限', '辅导员直连 /#/system 被重定向', hash === '#/' || hash === '#/students', hash)

      await page.goto(`${ADMIN}/#/org`, { waitUntil: 'domcontentloaded' })
      await page.waitForTimeout(1500)
      const hash2 = await page.evaluate(() => location.hash)
      record('权限', '辅导员直连 /#/org 被重定向（缺 org:read）', hash2 === '#/' || hash2 === '#/students', hash2)
      await ctx.close()
    }
  }

  /* ============ 四、界面异常与空态 ============ */
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    await ctx.addInitScript(([t, sid]) => {
      localStorage.setItem('fresh_admin_token', t)
      localStorage.setItem('fresh_admin_school', sid)
    }, [token, qztc.id])
    const page = await ctx.newPage()

    await page.goto(`${ADMIN}/#/students`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1200)
    const search = page.getByPlaceholder(/搜索|姓名|学号/).first()
    if (await search.count()) {
      await search.fill('不存在的学生zzz')
      await page.waitForTimeout(1500)
      const t = await page.evaluate(() => document.body.innerText)
      record('空态', '新生管理搜索无结果给出空态而非空白表格', /暂无|没有|未找到/.test(t), t.replace(/\s+/g, ' ').slice(0, 120))
    } else {
      record('空态', '新生管理搜索框', null, '未找到搜索输入框')
    }

    // 接口故障：让列表接口返回 500，页面应提示而非白屏
    await page.route('**/api/v1/admin/students**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"code":"INTERNAL_ERROR","message":"测试注入故障"}' }),
    )
    await page.goto(`${ADMIN}/#/reports`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(600)
    await page.goto(`${ADMIN}/#/students`, { waitUntil: 'domcontentloaded' })
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(2500)
    const failText = await page.evaluate(() => document.body.innerText)
    record('异常', '列表接口 500 时页面不白屏且有错误提示',
      failText.trim().length > 40 && /失败|错误|重试|请求编号/.test(failText),
      failText.replace(/\s+/g, ' ').slice(0, 140))
    await page.unroute('**/api/v1/admin/students**')
    await ctx.close()
  }

  /* ============ 五、流程编排页（修复后回归） ============ */
  {
    const flows = await api('/admin/flow/templates', { headers: { Authorization: `Bearer ${token}`, 'X-School-Id': qztc.id } })
    const flowId = (flows.body.items || [])[0]?.id
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    await ctx.addInitScript(([t, sid]) => {
      localStorage.setItem('fresh_admin_token', t)
      localStorage.setItem('fresh_admin_school', sid)
    }, [token, qztc.id])
    const page = await ctx.newPage()
    const failures = []
    page.on('response', (r) => {
      if (r.status() >= 400) failures.push(`${r.status()} ${new URL(r.url()).pathname}`)
    })
    await page.goto(`${ADMIN}/#/flows/${flowId}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(2000)
    const text = await page.evaluate(() => document.body.innerText)
    record('页面', '流程编排页可正常渲染', text.includes('节点') && failures.length === 0, `${text.replace(/\s+/g, ' ').slice(0, 90)} | ${failures.join(',')}`)
    await ctx.close()
  }

  /* ============ 六、学生端 ============ */
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    const page = await ctx.newPage()
    await page.goto(`${H5}/#/flow`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(1200)
    const hash = await page.evaluate(() => location.hash)
    record('导航', '学生端未登录跳登录', hash.startsWith('#/login'), hash)

    await page.goto(`${H5}/#/login`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(800)
    const loginBtn = page.getByRole('button', { name: /登录|进入/ }).last()
    await loginBtn.click()
    await page.waitForTimeout(800)
    const t = await page.evaluate(() => document.body.innerText)
    record('表单', '学生登录未选学校给提示', t.includes('请先选择你就读的学校'), t.replace(/\s+/g, ' ').slice(0, 100))
    await ctx.close()
  }

  {
    const stoken = await studentToken()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()

    await page.goto(`${H5}/#/flow/${NODE_ID}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const inputs = page.locator('input')
    const before = await inputs.count()

    // 触发校验：手机号聚焦后失焦
    const phone = page.locator('input[type="tel"]').first()
    await phone.click()
    await page.locator('h2').first().click().catch(() => {})
    await page.waitForTimeout(600)
    const text1 = await page.evaluate(() => document.body.innerText)
    const errCount = (text1.match(/请填写本人手机号/g) || []).length
    const after = await page.locator('input').count()
    record('表单', '字段报错后输入框仍在（NodeView 回归）', after === before && after >= 4, `输入框 ${before}→${after}`)
    record('表单', '同一条错误只渲染一次', errCount === 1, `出现 ${errCount} 次`)

    // 边界：逐字输入 12 位 → 只保留前 11 位（用真实键盘输入，fill 会与 maxlength 重写互相干扰）
    await phone.fill('')
    await phone.focus()
    for (const ch of '123456789012') {
      await page.keyboard.press(ch)
      await page.waitForTimeout(20)
    }
    await page.waitForTimeout(300)
    const val = await phone.inputValue()
    record('边界', '手机号超长输入截断为 11 位', val.length === 11 && val.startsWith('1234567890'), `实际 "${val}"`)

    // 非法号码 → 格式错误；合法号码 → 错误消失
    await page.waitForTimeout(300)
    const badText = await page.evaluate(() => document.body.innerText)
    record('表单', '非法手机号提示格式错误', badText.includes('格式不正确'), '')
    await phone.fill('13800138000')
    await page.waitForTimeout(500)
    const okText = await page.evaluate(() => document.body.innerText)
    record('表单', '合法手机号错误提示消失', !okText.includes('本人手机号格式不正确'), '')
    await ctx.close()
  }

  {
    // 绿色通道：说明过短
    const stoken = await studentToken()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    await page.goto(`${H5}/#/request`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1200)
    const ta = page.locator('textarea').first()
    if (await ta.count()) {
      await ta.fill('太短')
      await page.locator('h1, h2').first().click().catch(() => {})
      await page.waitForTimeout(500)
      const t = await page.evaluate(() => document.body.innerText)
      record('表单', '绿色通道说明少于 10 字被拦截', t.includes('至少 10 个字'), t.replace(/\s+/g, ' ').slice(0, 120))
    } else {
      record('表单', '绿色通道说明框', null, '未找到文本域')
    }
    await ctx.close()
  }

  /* ============ 七、窄屏响应式 ============ */
  {
    const stoken = await studentToken()
    const ctx = await browser.newContext({ viewport: { width: 320, height: 720 }, isMobile: true, hasTouch: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    const overflows = []
    for (const [name, route] of [['首页', '/#/'], ['流程', '/#/flow'], ['我的', '/#/me'], ['消息', '/#/messages']]) {
      await page.goto(H5 + route, { waitUntil: 'networkidle' })
      await page.waitForTimeout(900)
      const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      if (o > 2) overflows.push(`${name}+${o}px`)
    }
    record('响应式', '320px 宽学生端无横向溢出', overflows.length === 0, overflows.join(',') || '无溢出')
    await ctx.close()
  }

  await browser.close()
  await fs.writeFile(path.join(OUT, 'interaction.json'), JSON.stringify(results, null, 2), 'utf8')
  const failed = results.filter((r) => r.pass === false)
  console.log(`\n合计 ${results.length} 条，失败 ${failed.length} 条`)
  if (failed.length) console.log(failed.map((f) => `- ${f.group}/${f.name}: ${f.detail}`).join('\n'))
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
