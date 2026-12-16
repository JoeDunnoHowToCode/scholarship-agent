// 工作台外框在手機與桌機的導覽（對建置好的網頁，用真的視窗寬度）。先跑 npm run build。
// 假的頁面（jsdom）不知道視窗多寬，所以這幾項放在這裡而不是 npm test。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const row = (id) => ({
  id, name: `Sample Scholarship ${id}`, name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }],
  degrees: ['master'], status: 'active', stale: false, next_deadline: '2027-01-08', deadline_line: '2026-10-01 → 2027-01-08',
  no_date_text: null, score: 80, category: null, group: 'pass', time_reason: null, unclear: [], failed: [],
  amount_headline: '每月 €1,000', official_url: null, has_unseen_changes: false,
})
// 管理員已登入，列表有 8 筆（夠長，手機上要捲動才看得到最後）
const FAKE_API = {
  '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' },
  '/api/scholarships': { rows: [1, 2, 3, 4, 5, 6, 7, 8].map(row), scores_outdated: false, semantic: false },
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

const open = async (width) => {
  const page = await browser.newPage({ viewport: { width, height: 800 } })
  // 直接開列表頁：管理員開 / 會先轉址，轉址後網頁會把捲動位置拉回頁首，量位置的時機就不固定
  await page.goto(`${app.url}scholarships`, { waitUntil: 'networkidle' })
  return page
}

test('手機寬度：導覽在底部分頁，頂端不顯示導覽連結', async () => {
  const page = await open(375)
  const tabs = page.getByRole('navigation', { name: '底部分頁' })
  assert.equal(await tabs.isVisible(), true)
  assert.deepEqual(await tabs.getByRole('link').allInnerTexts(), ['今天', '獎學金', '問答', '通知'])
  assert.equal(await tabs.getByRole('link', { name: '獎學金' }).getAttribute('aria-current'), 'page')
  assert.equal(await page.getByRole('navigation', { name: '主要導覽' }).count(), 0)
  await page.close()
})

test('桌機寬度：導覽在頂端，沒有底部分頁', async () => {
  const page = await open(1024)
  assert.equal(await page.getByRole('navigation', { name: '主要導覽' }).isVisible(), true)
  assert.equal(await page.getByRole('navigation', { name: '底部分頁' }).count(), 0)
  await page.close()
})

test('手機寬度：捲到最底時，底部分頁沒有蓋住頁面最後的內容', async () => {
  const page = await open(375)
  // 捲到底和量位置放在同一步，中間不會被別的事情插進來
  const { footerBottom, tabsTop } = await page.evaluate(() => {
    window.scrollTo(0, document.documentElement.scrollHeight)
    return {
      footerBottom: document.querySelector('footer').getBoundingClientRect().bottom,
      tabsTop: document.querySelector('nav[aria-label="底部分頁"]').getBoundingClientRect().top,
    }
  })
  assert.ok(footerBottom <= tabsTop, `頁尾底部在 ${footerBottom}px，底部分頁從 ${tabsTop}px 開始`)
  await page.close()
})
