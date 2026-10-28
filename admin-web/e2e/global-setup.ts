import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { request as playwrightRequest, type FullConfig } from '@playwright/test'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '../..')
const AUTH_DIR = path.join(HERE, '.auth')
const FIXTURES = path.join(ROOT, 'results', 'e2e-20261026', 'fixtures.json')

function stateFile(origin: string, entries: Record<string, string>) {
  return {
    cookies: [],
    origins: [
      {
        origin,
        localStorage: Object.entries(entries).map(([name, value]) => ({ name, value })),
      },
    ],
  }
}

export default async function globalSetup(_config: FullConfig): Promise<void> {
  const fixtures = JSON.parse(fs.readFileSync(FIXTURES, 'utf-8')) as Record<string, string>
  fs.mkdirSync(AUTH_DIR, { recursive: true })

  const api = await playwrightRequest.newContext({
    baseURL: 'http://127.0.0.1:8000',
  })

  const adminLogin = await api.post('/api/v1/admin/auth/login', {
    data: { username: 'admin', password: 'Admin@12345' },
  })
  if (!adminLogin.ok()) throw new Error(`管理员登录失败: ${adminLogin.status()} ${await adminLogin.text()}`)
  const admin = await adminLogin.json()

  const studentLogin = await api.post('/api/v1/student/auth/login', {
    data: {
      school_id: fixtures.school_id,
      student_no: fixtures.student_no,
      password: fixtures.student_password,
      consent: true,
    },
  })
  if (!studentLogin.ok()) throw new Error(`学生登录失败: ${studentLogin.status()} ${await studentLogin.text()}`)
  const student = await studentLogin.json()

  fs.writeFileSync(
    path.join(AUTH_DIR, 'admin.json'),
    JSON.stringify(
      stateFile('http://127.0.0.1:5173', {
        fresh_admin_token: admin.access_token,
        fresh_admin_refresh: admin.refresh_token,
        fresh_admin_school: fixtures.school_id,
      }),
      null,
      2,
    ),
  )

  fs.writeFileSync(
    path.join(AUTH_DIR, 'h5.json'),
    JSON.stringify(
      stateFile('http://127.0.0.1:5174', {
        fresh_student_token: student.access_token,
        fresh_student_refresh: student.refresh_token,
        fresh_student_school: fixtures.school_id,
      }),
      null,
      2,
    ),
  )

  await api.dispose()
}
