/**
 * 录制 5 分钟演示视频。
 *
 * 前置：后端 8000、管理端 5173、H5 5174 已启动；数据库为 demo 库；
 * 环境变量建议 ENFORCE_PASSWORD_CHANGE=false、STUDENT_REQUIRE_ACTIVATION=false。
 *
 * 运行：
 *   node scripts/demo/record-demo.mjs
 *
 * 输出：results/demo-20261030/fresh-rag-demo-5min.mp4
 */
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const require = createRequire(
  path.join('D:/桌面/高校迎新/admin-web/package.json'),
)
const { chromium, request } = require('@playwright/test')

const ROOT = 'D:/桌面/高校迎新'
const API = 'http://127.0.0.1:8000/api/v1'
const ADMIN = 'http://127.0.0.1:5173'
const H5 = 'http://127.0.0.1:5174/m'
const OUT_DIR = path.join(ROOT, 'results/demo-20261030')
const VIDEO_DIR = path.join(OUT_DIR, 'raw')
const MP4 = path.join(OUT_DIR, 'fresh-rag-demo-5min.mp4')

fs.mkdirSync(VIDEO_DIR, { recursive: true })
fs.rmSync(MP4, { force: true })

async function login(api, pathname, data) {
  const res = await api.post(`${API}${pathname}`, { data })
  if (!res.ok()) throw new Error(`登录失败 ${pathname}: ${res.status()} ${await res.text()}`)
  return res.json()
}

async function main() {
  const api = await request.newContext()
  const admin = await login(api, '/admin/auth/login', {
    username: 'admin',
    password: 'Admin@12345',
  })
  const headers = { Authorization: `Bearer ${admin.access_token}` }
  const schools = await (await api.get(`${API}/admin/schools`, { headers })).json()
  const school = schools.find((s) => s.code === 'FJUT') || schools[0]
  if (!school) throw new Error('没有可用学校')

  const student = await login(api, '/student/auth/login', {
    school_id: school.id,
    student_no: '2026110001',
    password: 'MockPass2026',
    consent: true,
  })
  await api.dispose()

  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    deviceScaleFactor: 1,
    recordVideo: { dir: VIDEO_DIR, size: { width: 1280, height: 720 } },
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
        // about:blank 等无 localStorage 的页面直接跳过
      }
    },
    { admin, student, schoolId: school.id },
  )

  const page = await context.newPage()
  const hold = (seconds) => page.waitForTimeout(seconds * 1000)

  async function caption(text) {
    await page.evaluate((value) => {
      let el = document.getElementById('demo-caption')
      if (!el) {
        el = document.createElement('div')
        el.id = 'demo-caption'
        el.style.cssText = [
          'position:fixed', 'left:0', 'right:0', 'bottom:0', 'z-index:2147483647',
          'padding:14px 28px', 'background:rgba(15,23,42,.92)', 'color:#fff',
          'font:16px/1.55 "Microsoft YaHei","Noto Sans SC",sans-serif',
          'letter-spacing:.2px', 'box-shadow:0 -6px 20px rgba(0,0,0,.18)',
          'pointer-events:none', 'white-space:pre-line',
        ].join(';')
        document.body.appendChild(el)
      }
      el.textContent = value
    }, text)
  }

  async function scene(url, text, seconds) {
    await page.goto(url, { waitUntil: 'domcontentloaded' })
    await hold(1)
    await caption(text)
    await hold(seconds)
  }

  // 0:00–0:20 标题
  await page.goto(`file:///${ROOT}/results/demo-20261030/title.html`, {
    waitUntil: 'domcontentloaded',
  })
  await hold(15)

  await scene(`${ADMIN}/#/platform`, '平台超管先选学校；切校后统计、流程、新生都随学校变化。', 20)
  await scene(`${ADMIN}/#/`, '管理端数据概览：报到进度、院系分布与现场积压。', 20)
  await scene(`${ADMIN}/#/school`, '学校信息、校区与主题色都在后台配置，不改代码。', 18)
  await scene(`${ADMIN}/#/flows`, '流程节点有依赖关系，保存时做环检测；发布后学生端立即生效。', 18)
  await scene(`${ADMIN}/#/knowledge`, '知识库上传后自动解析、切块、建索引，回答带引用。', 18)

  await scene(`${H5}/#/`, '学生先选学校再登录；首页只显示自己的待办与进度。', 20)
  await scene(`${H5}/#/flow`, '按前置依赖逐项解锁；提交后进入待核验或已完成。', 18)
  await scene(`${H5}/#/dorm`, '选床是 15 分钟锁，确认后才真正占用。', 18)

  await scene(`${ADMIN}/#/checkin`, '现场扫码或输学号核销；报到码 60 秒过期，同一 jti 只落一条。', 18)
  await scene(`${ADMIN}/#/board`, '现场大屏 10 秒轮询预聚合指标，不扫全表。', 18)

  // AI 问答：输入问题并等待流式回答
  await page.goto(`${H5}/#/chat`, { waitUntil: 'domcontentloaded' })
  await hold(2)
  await caption('AI 只依据本校资料回答，并给出引用；资料没有答案时明确拒答。')
  const input = page.getByPlaceholder('输入你的问题，例如：学费怎么交')
  if (await input.count()) {
    await input.fill('报到需要带哪些材料')
    await page.getByLabel('发送').click().catch(() => {})
    await hold(22)
  } else {
    await hold(22)
  }

  // 评测与架构收尾
  await page.goto(`file:///${ROOT}/results/demo-20261030/architecture.html`, {
    waitUntil: 'domcontentloaded',
  }).catch(() => {})
  await hold(2)
  await caption('33/33 租户隔离；20 人抢床成功 1、冲突 19；RAG 全开 Recall@5 97.9%、拒答 84.6%。')
  await hold(18)

  await page.goto(`file:///${ROOT}/results/demo-20261030/conclusion.html`, {
    waitUntil: 'domcontentloaded',
  })
  await hold(15)

  const video = page.video()
  await context.close()
  await browser.close()

  if (!video) throw new Error('没有生成视频')
  const webm = await video.path()
  if (!fs.existsSync(webm)) throw new Error(`视频文件不存在: ${webm}`)
  execFileSync(
    'ffmpeg',
    ['-y', '-i', webm, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', MP4],
    { stdio: 'inherit' },
  )
  console.log(`已生成 ${MP4}`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
