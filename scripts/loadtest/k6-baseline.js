// k6 基线：登录、仪表盘、名单列表；可选 SSE 问答（CHAT_VUS>0 时启用）。
// 用法见同目录 README。
import http from 'k6/http'
import { check, sleep } from 'k6'

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8000'
const ADMIN_USER = __ENV.ADMIN_USER || 'admin'
const ADMIN_PASS = __ENV.ADMIN_PASS || 'Admin@12345'
const CHAT_VUS = Number(__ENV.CHAT_VUS || 0)
const CHAT_DURATION = __ENV.CHAT_DURATION || '2m'
const CHAT_QUESTION = __ENV.CHAT_QUESTION || '宿舍床位怎么选？'
const STUDENT_TOKEN = __ENV.STUDENT_TOKEN || ''
const STUDENT_SCHOOL_ID = __ENV.STUDENT_SCHOOL_ID || ''
const STUDENT_NO = __ENV.STUDENT_NO || ''
const STUDENT_PASS = __ENV.STUDENT_PASS || ''
const CONSENT_VERSION = __ENV.CONSENT_VERSION || '2026.09'

const scenarios = {
  dashboard: { executor: 'constant-vus', vus: 20, duration: '2m', exec: 'dashboard' },
  students: { executor: 'constant-vus', vus: 10, duration: '2m', exec: 'students' },
}

const thresholds = {
  http_req_failed: ['rate<0.01'],
  http_req_duration: ['p(95)<1000'],
}

if (CHAT_VUS > 0) {
  scenarios.chat = { executor: 'constant-vus', vus: CHAT_VUS, duration: CHAT_DURATION, exec: 'chat' }
  // SSE 首字延迟用 http_req_waiting 近似；完整响应时长单独放宽
  thresholds['http_req_waiting{scenario:chat}'] = ['p(95)<3000']
  thresholds['http_req_duration{scenario:chat}'] = ['p(95)<30000']
}

export const options = { scenarios, thresholds }

function jsonHeaders(token) {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }
}

export function setup() {
  const login = http.post(
    `${BASE}/api/v1/admin/auth/login`,
    JSON.stringify({ username: ADMIN_USER, password: ADMIN_PASS }),
    { headers: { 'Content-Type': 'application/json' } },
  )
  check(login, { 'login ok': (r) => r.status === 200 })
  const token = login.json('access_token')
  const schools = http.get(`${BASE}/api/v1/admin/schools`, { headers: jsonHeaders(token) })
  const schoolId = schools.json()[0].id

  let studentToken = STUDENT_TOKEN
  if (CHAT_VUS > 0 && !studentToken) {
    if (!STUDENT_SCHOOL_ID || !STUDENT_NO || !STUDENT_PASS) {
      throw new Error('CHAT_VUS>0 需要 STUDENT_TOKEN，或同时提供 STUDENT_SCHOOL_ID/STUDENT_NO/STUDENT_PASS')
    }
    const stu = http.post(
      `${BASE}/api/v1/student/auth/login`,
      JSON.stringify({
        school_id: STUDENT_SCHOOL_ID,
        student_no: STUDENT_NO,
        password: STUDENT_PASS,
        consent: true,
        consent_version: CONSENT_VERSION,
      }),
      { headers: { 'Content-Type': 'application/json' } },
    )
    check(stu, { 'student login ok': (r) => r.status === 200 })
    studentToken = stu.json('access_token')
  }
  return { token, schoolId, studentToken }
}

export function dashboard(data) {
  const res = http.get(`${BASE}/api/v1/admin/system/dashboard`, {
    headers: { Authorization: `Bearer ${data.token}`, 'X-School-Id': data.schoolId },
  })
  check(res, { 'dashboard 200': (r) => r.status === 200 })
  sleep(1)
}

export function students(data) {
  const res = http.get(`${BASE}/api/v1/admin/students?page=1&size=20`, {
    headers: { Authorization: `Bearer ${data.token}`, 'X-School-Id': data.schoolId },
  })
  check(res, { 'students 200': (r) => r.status === 200 })
  sleep(1)
}

export function chat(data) {
  const res = http.post(
    `${BASE}/api/v1/student/chat/stream`,
    JSON.stringify({ question: CHAT_QUESTION }),
    {
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        Authorization: `Bearer ${data.studentToken}`,
      },
      timeout: '60s',
    },
  )
  check(res, {
    'chat 200': (r) => r.status === 200,
    'chat has data': (r) => (r.body || '').includes('event:'),
  })
  sleep(2)
}
