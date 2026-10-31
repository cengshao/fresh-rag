import { createRequire } from 'node:module'
import path from 'node:path'

const require = createRequire(path.join('D:/桌面/高校迎新/admin-web/package.json'))
const { chromium } = require('@playwright/test')

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
await page.goto('file:///D:/桌面/高校迎新/results/p0/offline-pack.html', {
  waitUntil: 'load',
})
await page.waitForTimeout(800)
await page.pdf({
  path: 'D:/桌面/高校迎新/results/p0/答辩兜底包.pdf',
  printBackground: true,
  preferCSSPageSize: true,
})
await browser.close()
console.log('PDF written')
