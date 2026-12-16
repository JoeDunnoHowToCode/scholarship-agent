// 問答與通知頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

// 故意放很長的名稱與網址，確認不會把版面撐寬
const LONG_URL = 'https://www.example.org/a/very/long/path/without/any/break/application-form-2027-international'
const event = (id, change = {}) => ({
  id, kind: 'change', title: `Sample International Postgraduate Research Excellence Scholarship ${id}`, scholarship_id: id,
  lines: ['截止日 2027-01-07 → 2027-01-08'], url: LONG_URL, status: 'sent', created_at: '2026-12-16T00:12:00Z', sent_at: '2026-12-16T00:12:00Z', ...change,
})
const FAKE_API = {
  '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' },
  '/api/events': [event(1), event(2, { status: 'failed' }), event(3, { kind: 'system', scholarship_id: null })],
  // 假的回答，不會送到 AI
  '/api/ask': {
    route: 'document', notes: [], answer: '要交履歷與成績單。[1]', citations: [{ id: '1', where: LONG_URL }], invalid: [],
    listed: [{ id: 1, name: 'Sample Scholarship', closes_at: '2027-01-08T15:59:00Z', status: 'open', label: null, nationality_unclear: false, deadline_unverified: false, official_url: null }],
    candidates: [{ id: 2, name: 'Sample Scholarship 2' }],
  },
}

let browser, app
before(async () => {
  app = await serveBuiltApp(FAKE_API)
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

// 手機上小於 44px 的按鈕與連結
const tooSmall = (page) =>
  page.locator('main a, main button').evaluateAll((all) => all.filter((item) => item.getBoundingClientRect().height < 44).map((item) => item.textContent))
const noSideScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)

test('問答與通知頁在四種寬度都沒有水平捲軸', async () => {
  for (const path of ['ask', 'notifications']) assert.deepEqual(await checkLayout(browser, `${app.url}${path}`), [])
})

test('手機寬度：通知頁的按鈕與連結至少 44px 高', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${app.url}notifications`, { waitUntil: 'networkidle' })
  assert.deepEqual(await tooSmall(page), [])
  await page.close()
})

test('手機寬度：有回答時，長網址不會把頁面撐寬，連結至少 44px 高', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${app.url}ask`, { waitUntil: 'networkidle' })
  await page.getByLabel('想問什麼？').fill('要交哪些文件？')
  await page.getByRole('button', { name: '送出' }).click()
  await page.getByRole('region', { name: '回答' }).waitFor()
  assert.equal(await noSideScroll(page), true)
  assert.deepEqual(await tooSmall(page), [])
  await page.close()
})
