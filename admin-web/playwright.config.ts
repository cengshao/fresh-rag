import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..')
const BACKEND = path.join(ROOT, 'backend')
const PYTHON =
  process.env.PYTHON_BIN ||
  (process.platform === 'win32'
    ? path.join(BACKEND, '.venv', 'Scripts', 'python.exe')
    : path.join(BACKEND, '.venv', 'bin', 'python'))
const RESULTS = path.join(ROOT, 'results', 'e2e-20261026')
// 每次运行用独立目录：避免 Playwright 清理上次的 trace/截图时触发批量删除保护
const RUN_ID = process.env.PW_RUN_ID || new Date().toISOString().replace(/[:.]/g, '-')

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [
    ['list'],
    ['html', { outputFolder: path.join(RESULTS, 'playwright-report', RUN_ID), open: 'never' }],
  ],
  outputDir: path.join(RESULTS, 'playwright-artifacts', RUN_ID),
  use: {
    ...devices['Desktop Chrome'],
    headless: true,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'off',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
  },
  projects: [
    {
      name: 'admin',
      testMatch: 'admin-*.spec.ts',
      testIgnore: ['guest.spec.ts', 'h5-*.spec.ts'],
      use: {
        baseURL: 'http://127.0.0.1:5173',
        storageState: './e2e/.auth/admin.json',
      },
    },
    {
      name: 'h5',
      testMatch: 'h5-*.spec.ts',
      testIgnore: ['admin-*.spec.ts', 'guest.spec.ts'],
      use: {
        baseURL: 'http://127.0.0.1:5174',
        storageState: './e2e/.auth/h5.json',
      },
    },
    {
      name: 'guest',
      testMatch: 'guest.spec.ts',
      testIgnore: ['admin-*.spec.ts', 'h5-*.spec.ts'],
      use: { baseURL: 'http://127.0.0.1:5173' },
    },
    {
      name: 'a11y',
      testMatch: 'a11y.spec.ts',
      use: { baseURL: 'http://127.0.0.1:5173' },
    },
  ],
  webServer: [
    {
      command: `"${PYTHON}" -m uvicorn app.main:app --host 127.0.0.1 --port 8000`,
      cwd: BACKEND,
      port: 8000,
      timeout: 120_000,
      reuseExistingServer: true,
      env: {
        PYTHONIOENCODING: 'utf-8',
        DATABASE_URL: `sqlite+aiosqlite:///${path.join(BACKEND, 'data', 'review-e2e.db').replace(/\\/g, '/')}`,
        SEED_ON_STARTUP: 'false',
        STUDENT_REQUIRE_ACTIVATION: 'true',
        RATE_LIMIT_ENABLED: 'false',
      },
    },
    {
      command: 'npm run dev -- --port 5173 --strictPort',
      cwd: HERE,
      port: 5173,
      timeout: 120_000,
      reuseExistingServer: true,
    },
    {
      command: 'npm run dev -- --port 5174 --strictPort',
      cwd: path.join(ROOT, 'h5-web'),
      port: 5174,
      timeout: 120_000,
      reuseExistingServer: true,
    },
  ],
})
