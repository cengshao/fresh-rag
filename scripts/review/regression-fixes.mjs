/**
 * 本轮整改（a720d72）专项回归：逐条验证 30 项缺陷的修复效果。
 *
 * 分三类断言：
 *   [运行时] 用真实浏览器触发交互，观察 DOM/请求/弹窗
 *   [接口]   直接打后端，验证契约与权限
 *   [静态]   读取源码断言关键实现仍在位（防止后续重构回退）
 *
 * 前置：三端已启动；REVIEW_USER/REVIEW_PASS 指向一个临时辅导员账号（缺失则跳过权限组）。
 * 用法：node scripts/review/regression-fixes.mjs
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
const REVIEW_USER = process.env.REVIEW_USER || ''
const REVIEW_PASS = process.env.REVIEW_PASS || 'Review@2026'
const NODE_ID = '48ceda2f-ddc8-4a9c-a22c-df59c6db562c'

const results = []
function check(id, name, pass, detail = '') {
  results.push({ id, name, pass, detail: String(detail).slice(0, 300) })
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` — ${detail}` : ''}`)
}
function skip(id, name, why) {
  results.push({ id, name, pass: null, detail: why })
  console.log(`SKIP [${id}] ${name} — ${why}`)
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

async function studentLogin() {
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
  const schools = (await api('/public/schools')).body
  const qztc = schools.find((s) => s.code === 'QZTC')
  const templates = await api('/admin/flow/templates', {
    headers: { Authorization: `Bearer ${token}`, 'X-School-Id': qztc.id },
  })
  const flowId = (templates.body.items || [])[0]?.id
  const browser = await chromium.launch()

  const adminCtx = async (tok = token, sid = qztc.id) => {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' })
    await ctx.addInitScript(
      ([t, s]) => {
        localStorage.setItem('fresh_admin_token', t)
        if (s) localStorage.setItem('fresh_admin_school', s)
      },
      [tok, sid],
    )
    return ctx
  }

  /* ---------------- A. 流程编排只读（D01/D08） ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    const bad = []
    page.on('response', (r) => {
      if (r.status() >= 400) bad.push(`${r.status()} ${new URL(r.url()).pathname}`)
    })
    await page.goto(`${ADMIN}/#/flows/${flowId}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const text = await page.evaluate(() => document.body.innerText)
    const saveBtn = page.getByRole('button', { name: '保存' }).first()
    const disabled = await saveBtn.isDisabled().catch(() => true)
    check('D01', '流程编排页无模块错误且正常渲染', bad.length === 0 && text.includes('环节时间线'), bad.join(',') || '0 个失败请求')
    check('D08', '已发布流程进入只读：顶部提示 + 保存禁用', text.includes('不可直接修改') && disabled, `提示=${text.includes('不可直接修改')} 保存禁用=${disabled}`)
    await ctx.close()
  }

  /* ---------------- B. 学校管理二次确认（D05/D06） ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    const writes = []
    page.on('request', (r) => {
      if (r.method() === 'DELETE' && r.url().includes('/admin/schools/')) writes.push('DELETE')
      if (r.method() === 'POST' && r.url().includes('/status')) writes.push('POST status')
    })
    page.on('dialog', (d) => d.dismiss())

    await page.goto(`${ADMIN}/#/schools`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1200)
    // 卡片右上角的三点菜单
    const menu = page.locator('article div.relative > button').first()
    await menu.click()
    await page.getByRole('button', { name: /删除学校/ }).click()
    await page.waitForTimeout(400)
    let body = await page.evaluate(() => document.body.innerText)
    const askDelete = body.includes('硬删除') && body.includes('不可恢复')
    await page.getByRole('button', { name: '取消' }).click()
    await page.waitForTimeout(400)
    check('D05', '删除学校先弹确认，取消后无删除请求', askDelete && writes.length === 0, `弹窗=${askDelete} 写请求=${writes.join('|') || '无'}`)

    await menu.click()
    await page.getByRole('button', { name: /停用学校/ }).click()
    await page.waitForTimeout(400)
    body = await page.evaluate(() => document.body.innerText)
    const askSuspend = body.includes('进入只读')
    await page.getByRole('button', { name: '取消' }).click()
    await page.waitForTimeout(400)
    check('D06', '停用学校先弹确认，取消后无状态变更请求', askSuspend && writes.length === 0, `弹窗=${askSuspend} 写请求=${writes.join('|') || '无'}`)
    await ctx.close()
  }

  /* ---------------- C. 学校信息（D10/D29） ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    const dialogs = []
    page.on('dialog', async (d) => {
      dialogs.push(d.message())
      await d.dismiss()
    })
    await page.goto(`${ADMIN}/#/school`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const text = await page.evaluate(() => document.body.innerText)
    check('D10', '学校信息不再出现无效的「启用状态」开关', !text.includes('启用状态'), text.includes('启用状态') ? '仍存在' : '已移除')

    const nameInput = page.getByPlaceholder('如：启明大学').first()
    if (await nameInput.count()) {
      const origin = await nameInput.inputValue()
      await nameInput.fill(`${origin}·测试`)
      await page.locator('a, button').filter({ hasText: '数据概览' }).first().click()
      await page.waitForTimeout(800)
      check('D29', '有未保存修改时离开页面会二次确认', dialogs.length > 0, dialogs[0] || '未弹出确认')
      await page.reload({ waitUntil: 'domcontentloaded' })
    } else {
      skip('D29', '学校信息离开守卫', '未找到学校全称输入框')
    }
    await ctx.close()
  }

  /* ---------------- D. 床位释放确认（D09） ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    const releases = []
    page.on('request', (r) => {
      if (r.url().includes('/release')) releases.push(r.url())
    })
    await page.goto(`${ADMIN}/#/dorm`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const bed = page.locator('[title^="点击释放"]').first()
    if (await bed.count()) {
      await bed.click()
      await page.waitForTimeout(500)
      const text = await page.evaluate(() => document.body.innerText)
      const ask = text.includes('确定释放')
      await page.getByRole('button', { name: '取消' }).click()
      await page.waitForTimeout(400)
      check('D09', '释放床位先弹确认，取消后无释放请求', ask && releases.length === 0, `弹窗=${ask} 释放请求=${releases.length}`)
    } else {
      skip('D09', '释放床位确认', '当前没有已入住床位')
    }
    await ctx.close()
  }

  /* ---------------- E. 新生管理（D16/D19） ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    await page.goto(`${ADMIN}/#/students`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const importVisible = await page.getByRole('button', { name: /导入名单/ }).count()
    check('D16', '平台超管仍可见导入按钮（权限未误杀）', importVisible > 0, `按钮数=${importVisible}`)

    const next = page.locator('[aria-label="下一页"]').first()
    if (await next.count()) {
      await next.click()
      await page.waitForTimeout(1200)
      let pageParam = null
      const onReq = (r) => {
        if (r.url().includes('/admin/students?') && r.url().includes('page=')) {
          pageParam = new URL(r.url()).searchParams.get('page')
        }
      }
      const deptSelect = page.locator('select').filter({ hasText: '全部院系' }).first()
      const options = await deptSelect.locator('option').count()
      if (options > 1) {
        page.on('request', onReq)
        await deptSelect.selectOption({ index: 1 })
        await page.waitForTimeout(1500)
        page.off('request', onReq)
        check('D19', '切换筛选后回到第 1 页', pageParam === '1', `请求 page=${pageParam}`)
      } else {
        skip('D19', '切换筛选后回到第 1 页', '院系下拉无选项')
      }
    } else {
      skip('D19', '分页越界回退', '数据量不足一页')
    }
    await ctx.close()
  }

  /* ---------------- F. 权限（辅导员） ---------------- */
  {
    const login = await api('/admin/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: REVIEW_USER, password: REVIEW_PASS }),
    })
    if (!REVIEW_USER || login.status !== 200) {
      skip('D16', '辅导员写按钮不可见', `临时账号不可用（${login.status}）`)
      skip('D15', '辅导员可进消息页', '同上')
    } else {
      const ctx = await adminCtx(login.body.access_token, qzttcId(qztc))
      const page = await ctx.newPage()
      await page.goto(`${ADMIN}/#/students`, { waitUntil: 'networkidle' })
      await page.waitForTimeout(1500)
      const imp = await page.getByRole('button', { name: /导入名单/ }).count()
      check('D16', '辅导员看不到导入/重置等写按钮', imp === 0, `导入按钮数=${imp}`)

      await page.goto(`${ADMIN}/#/messages`, { waitUntil: 'networkidle' })
      await page.waitForTimeout(1500)
      const msgText = await page.evaluate(() => document.body.innerText)
      const sendBtn = await page.getByRole('button', { name: '发送' }).count()
      check('D15', '辅导员可进消息页但无发送按钮（notice:read 通过、write 收口）',
        msgText.includes('已发送') && sendBtn === 0, `页面可读=${msgText.includes('已发送')} 发送按钮=${sendBtn}`)

      await page.goto(`${ADMIN}/#/school`, { waitUntil: 'networkidle' })
      await page.waitForTimeout(1500)
      const save = await page.getByRole('button', { name: '保存配置' }).count()
      check('D16', '辅导员可看学校信息但无保存按钮（campus:read 放开、school:write 收口）', save === 0, `保存按钮=${save}`)
      await ctx.close()
    }
  }

  /* ---------------- G. 学生端 ---------------- */
  {
    /* 登录页同意框默认未勾选（D12） */
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    const page = await ctx.newPage()
    await page.goto(`${H5}/#/login`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1000)
    const checked = await page.locator('input[type="checkbox"]').first().isChecked().catch(() => null)
    check('D12', '登录页同意框默认不勾选', checked === false, `checked=${checked}`)
    await ctx.close()
  }

  {
    /* 激活页身份证可整串粘贴（D13） */
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    await ctx.grantPermissions(['clipboard-read', 'clipboard-write'])
    const page = await ctx.newPage()
    await page.goto(`${H5}/#/activate`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1000)
    const idInput = page.locator('input[placeholder*="身份证"]').first()
    if (await idInput.count()) {
      const maxLength = await idInput.getAttribute('maxlength')
      await idInput.click()
      await page.evaluate(() => navigator.clipboard.writeText('350500200709233324'))
      await page.keyboard.press('Control+V')
      await page.waitForTimeout(300)
      const value = await idInput.inputValue()
      check('D13', '身份证支持粘贴 18 位并保留（不再截成前 6 位）', maxLength === '18' && value.length === 18, `maxlength=${maxLength} 值长度=${value.length}`)
    } else {
      skip('D13', '激活页身份证粘贴', '未找到输入框')
    }
    await ctx.close()
  }

  {
    /* 手机号 86 清洗 + 错误唯一（D03/D11） */
    const stoken = await studentLogin()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    await ctx.grantPermissions(['clipboard-read', 'clipboard-write'])
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    await page.goto(`${H5}/#/flow/${NODE_ID}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const before = await page.locator('input').count()
    const phone = page.locator('input[type="tel"]').first()
    await phone.click()
    await page.locator('h2').first().click()
    await page.waitForTimeout(400)
    const text = await page.evaluate(() => document.body.innerText)
    const errCount = (text.match(/请填写本人手机号/g) || []).length
    const after = await page.locator('input').count()
    check('D03', '字段报错后输入框仍在且错误只出现一次', before === after && errCount === 1, `输入框 ${before}→${after}，错误 ${errCount} 次`)

    await page.evaluate(() => navigator.clipboard.writeText('8613800138000'))
    await phone.click()
    await page.keyboard.press('Control+V')
    await page.waitForTimeout(400)
    const phoneValue = await phone.inputValue()
    check('D11', '粘贴 +86 号码正确清洗为 11 位', phoneValue === '13800138000', `实际 "${phoneValue}"`)
    await ctx.close()
  }

  {
    /* 报到码到期自动换码（D14） */
    const stoken = await studentLogin()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    let calls = 0
    await page.route('**/api/v1/student/checkin/qr', async (route) => {
      calls += 1
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          token: `tok-${calls}`,
          expires_in: 2,
          expires_at: new Date(Date.now() + 2000).toISOString(),
          nodes: [],
          checkin_status: 'pending',
          progress_percent: 0,
        }),
      })
    })
    await page.goto(`${H5}/#/checkin-code`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(5000)
    check('D14', '报到码倒计时归零后自动重新获取', calls >= 2, `接口调用 ${calls} 次`)
    await ctx.close()
  }

  {
    /* 行程回填失败禁止覆盖保存（D28） */
    const stoken = await studentLogin()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    let posts = 0
    await page.route('**/api/v1/student/requests/arrival', (route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill({ status: 500, contentType: 'application/json', body: '{"code":"INTERNAL_ERROR","message":"注入故障"}' })
      }
      posts += 1
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' })
    })
    await page.goto(`${H5}/#/arrival`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1200)
    const saveBtn = page.getByRole('button', { name: /保存/ }).first()
    await saveBtn.click()
    await page.waitForTimeout(800)
    const text = await page.evaluate(() => document.body.innerText)
    check('D28', '行程回填失败时保存被拦截，不发写请求', posts === 0 && /尚未加载成功/.test(text), `POST=${posts} 提示=${/尚未加载成功/.test(text)}`)

    // 失败后必须能恢复：改回正常响应并点「重新加载」
    await page.unroute('**/api/v1/student/requests/arrival')
    await page.route('**/api/v1/student/requests/arrival', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
    )
    await page.getByRole('button', { name: '重新加载' }).click()
    await page.waitForTimeout(1200)
    const afterText = await page.evaluate(() => document.body.innerText)
    check('D28', '行程页失败后可重试恢复（不再永久锁死）', !afterText.includes('行程读取失败'), afterText.replace(/\s+/g, ' ').slice(0, 60))
    await ctx.close()
  }

  {
    /* 学生端失败态（D25） */
    const stoken = await studentLogin()
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })
    await ctx.addInitScript((t) => localStorage.setItem('fresh_student_token', t), stoken)
    const page = await ctx.newPage()
    await page.route('**/api/v1/student/home*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"code":"INTERNAL_ERROR","message":"注入故障"}' }),
    )
    await page.goto(`${H5}/#/`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    const text = await page.evaluate(() => document.body.innerText)
    check('D25', '学生端首页接口故障时显示错误提示与重试', /加载失败/.test(text) && /重新加载/.test(text), text.replace(/\s+/g, ' ').slice(0, 80))
    await ctx.close()
  }

  /* ---------------- H. 接口与静态 ---------------- */
  {
    const h = { Authorization: `Bearer ${token}`, 'X-School-Id': qztc.id }
    const r200 = await api('/admin/school/majors?page=1&size=100', { headers: h })
    const r422 = await api('/admin/school/majors?page=1&size=200', { headers: h })
    check('D04', '收费项相关接口：size=100 可用、size=200 被拒（前端已改用 100）', r200.status === 200 && r422.status === 422, `100→${r200.status} 200→${r422.status}`)

    const read = async (p) => fs.readFile(path.join(ROOT, p), 'utf8')
    const adminPkg = JSON.parse(await read('admin-web/package.json'))
    const h5Pkg = JSON.parse(await read('h5-web/package.json'))
    check('D02', '两端 typecheck 使用 vue-tsc -b', adminPkg.scripts.typecheck === 'vue-tsc -b' && h5Pkg.scripts.typecheck === 'vue-tsc -b', `${adminPkg.scripts.typecheck} / ${h5Pkg.scripts.typecheck}`)

    const nodeView = await read('h5-web/src/views/NodeView.vue')
    check('D26', '删除材料保留二次确认', nodeView.includes('确定删除这份材料吗'))
    check('D27', '单选无选项时回退为文本输入', nodeView.includes("f.type === 'radio' && (f.options || []).length"))

    const dataTable = await read('admin-web/src/components/DataTable.vue')
    check('D19', '分页组件保留越界回退', dataTable.includes('props.page > pages.value'))

    const panel = await read('admin-web/src/components/FlowNodePanel.vue')
    check('D20', '字段/材料 key 使用唯一序号', panel.includes('function nextKey'))
    check('D21', '缴费金额带上下限', panel.includes('min: 0, max: 1000000'))

    const chat = await read('h5-web/src/views/ChatView.vue')
    check('D18', '流式问答有 finally 复位', /finally\s*\{[\s\S]{0,120}sending\.value = false/.test(chat))

    const t1 = await read('admin-web/src/views/SchoolsView.vue')
    const t2 = await read('admin-web/src/components/SchoolWizard.vue')
    const t3 = await read('admin-web/src/views/SystemView.vue')
    const pwdCount = [t1, t2, t3].filter((s) => s.includes('type="password"')).length
    check('D23', '三处密码输入框均为 password 类型', pwdCount === 3, `命中 ${pwdCount}/3`)

    const board = await read('admin-web/src/views/BoardView.vue')
    check('D30', '大屏轮询有并发锁', board.includes('if (inflight) return'))
  }


  /* ---------------- I. 补充：失败态、保存回归与静态约束 ---------------- */
  {
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    await page.route('**/api/v1/admin/messages*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"code":"INTERNAL_ERROR","message":"注入故障"}' }),
    )
    await page.goto(`${ADMIN}/#/messages`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1800)
    const msgText = await page.evaluate(() => document.body.innerText)
    check('D17', '消息页接口故障显示错误态而非「没有发送过消息」', msgText.includes('读取消息失败'), msgText.includes('读取消息失败') ? '错误态' : '未出现')

    await page.unroute('**/api/v1/admin/messages*')
    await page.route('**/api/v1/admin/recycle-bin*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"code":"INTERNAL_ERROR","message":"注入故障"}' }),
    )
    await page.goto(`${ADMIN}/#/recycle`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1800)
    const recText = await page.evaluate(() => document.body.innerText)
    check('D17', '回收站接口故障显示错误态而非「回收站是空的」', recText.includes('加载回收站失败'), recText.includes('加载回收站失败') ? '错误态' : '未出现')
    await ctx.close()
  }

  {
    // 回归：移除 is_active 后学校信息仍能正常保存（用原值提交，不改数据）
    const ctx = await adminCtx()
    const page = await ctx.newPage()
    await page.goto(`${ADMIN}/#/school`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1600)
    await page.getByRole('button', { name: '保存配置' }).click()
    await page.waitForTimeout(1800)
    const text = await page.evaluate(() => document.body.innerText)
    check('D10', '学校信息保存链路未被表单改动破坏', /已保存/.test(text), text.replace(/\s+/g, ' ').slice(0, 60))
    await ctx.close()
  }

  {
    // 辅导员确实具备校区读取权限（D07 的后端侧证据）
    const login = await api('/admin/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: REVIEW_USER, password: REVIEW_PASS }),
    })
    if (login.status === 200) {
      const campuses = await api('/admin/school/campuses/all', {
        headers: { Authorization: `Bearer ${login.body.access_token}`, 'X-School-Id': qztc.id },
      })
      check('D07', '辅导员可读取校区列表（campus:read 已生效）', campuses.status === 200, `HTTP ${campuses.status}`)
    } else {
      skip('D07', '辅导员读取校区列表', '临时账号不可用')
    }

    const read = async (p) => fs.readFile(path.join(ROOT, p), 'utf8')
    const seed = await read('backend/app/db/seed_data.py')
    const deptIdx = seed.indexOf('"code": "dept_admin"')
    const counselorIdx = seed.indexOf('"code": "counselor"')
    const deptBlock = seed.slice(deptIdx, counselorIdx)
    check('D07', '内置 dept_admin 已声明 campus:read', deptBlock.includes('campus:read'))

    const messages = await read('admin-web/src/views/MessagesView.vue')
    check('D22', '消息列表保留「加载更多」入口', messages.includes('加载更多'))
    check('D22', '加载更多失败会回退页码', messages.includes('page.value = next - 1'))
    const flowList = await read('admin-web/src/views/FlowListView.vue')
    check('D24', '流程删除确认按钮带 loading 防重', flowList.includes(':loading="acting === confirmDelete?.id"'))
  }

  await browser.close()
  await fs.writeFile(path.join(OUT, 'regression.json'), JSON.stringify(results, null, 2), 'utf8')
  const failed = results.filter((r) => r.pass === false)
  console.log(`\n合计 ${results.length} 条，通过 ${results.filter((r) => r.pass).length}，失败 ${failed.length}，跳过 ${results.filter((r) => r.pass === null).length}`)
  if (failed.length) console.log(failed.map((f) => `- [${f.id}] ${f.name}: ${f.detail}`).join('\n'))
}

function qzttcId(school) {
  return school.id
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
