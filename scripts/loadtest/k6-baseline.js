// k6 基线：登录、仪表盘、名单列表。用法见同目录 README。
import http from 'k6/http'
import { check, sleep } from 'k6'

export const options = {
  scenarios: {
    dashboard: { executor: 'constant-vus', vus: 20, duration: '2m', exec: 'dashboard' },
    students: { executor: 'constant-vus', vus: 10, duration: '2m', exec: 'students' },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
  },
}

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8000'
const USER = __ENV.ADMIN_USER || 'admin'
const PASS = __ENV.ADMIN_PASS || 'Admin@12345'

export function setup() {
  const login = http.post(
    `${BASE}/api/v1/admin/auth/login`,
    JSON.stringify({ username: USER, password: PASS }),
    { headers: { 'Content-Type': 'application/json' } },
  )
  check(login, { 'login ok': (r) => r.status === 200 })
  const token = login.json('access_token')
  const schools = http.get(`${BASE}/api/v1/admin/schools`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const schoolId = schools.json()[0].id
  return { token, schoolId }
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
