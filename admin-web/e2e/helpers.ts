import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Page } from '@playwright/test'

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const RESULTS = path.resolve(HERE, '../../results/e2e-20261026')
export const FIXTURES = JSON.parse(
  fs.readFileSync(path.join(RESULTS, 'fixtures.json'), 'utf-8'),
) as Record<string, string>

export interface PageIssues {
  errors: string[]
  serverErrors: string[]
}

const IGNORED = [/favicon/i, /ResizeObserver/i, /ERR_NETWORK_CHANGED/i]

export function watchPage(page: Page): PageIssues {
  const issues: PageIssues = { errors: [], serverErrors: [] }
  page.on('pageerror', (error) => issues.errors.push(`pageerror: ${error.message}`))
  page.on('console', (msg) => {
    if (msg.type() !== 'error') return
    const text = msg.text()
    if (IGNORED.some((pattern) => pattern.test(text))) return
    issues.errors.push(`console: ${text}`)
  })
  page.on('response', (response) => {
    if (response.status() >= 500) {
      issues.serverErrors.push(`${response.status()} ${response.request().method()} ${response.url()}`)
    }
  })
  return issues
}

export function assertClean(issues: PageIssues, where: string): void {
  if (issues.errors.length || issues.serverErrors.length) {
    throw new Error(
      `${where} 存在问题:\n${[...issues.errors, ...issues.serverErrors].join('\n')}`,
    )
  }
}

export async function snap(page: Page, name: string): Promise<void> {
  const dir = path.join(RESULTS, 'screens')
  fs.mkdirSync(dir, { recursive: true })
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true })
}
