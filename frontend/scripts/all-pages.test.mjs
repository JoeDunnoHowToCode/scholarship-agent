// 每一頁都檢查一次（對建置好的網頁，用真的 Chrome）。先跑 npm run build。新增頁面時，把網址加進下面兩個清單。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const VISITOR_PAGES = ['', 'scholarships', 'scholarships/7', 'about', 'no-such-page']
const OWNER_PAGES = ['today', 'scholarships', 'scholarships/7', 'ask', 'notifications', 'profile', 'settings', 'logs']

const row = {
  id: 7, name: 'Sample Scholarship', name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'], status: 'active',
  stale: false, next_deadline: '2027-01-08T09:59:00Z', deadline_line: '2026-10-01 → 2027-01-08（開放中）', no_date_text: null, score: 80, category: null,
  group: 'pass', time_reason: null, unclear: [], failed: [], amount_headline: '每月 €1,000', official_url: null, has_unseen_changes: false,
}
const detail = {
  id: 7, has_unseen_changes: false, name: 'Sample Scholarship', name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'],
  fields: [], coverage: null, amount: null, amounts: [], deadline_line: '2026-10-01 → 2027-01-08（開放中）', amount_headline: null, language_requirements: null,
  other_eligibility: null, how_to_apply: 'unclear', how_to_apply_evidence: null, how_to_apply_check: null, no_date_text: null, nationality_groups: [],
  nationality_scope: 'all', nationalities: [], nationality_conditions: null, nationality_evidence: null, nationality_check: null, degrees_evidence: null,
  degrees_check: null, official_url: 'https://www.example.org/apply', status: 'active', stale: false, last_verified_at: null, categories: [], cycles: [], summary: [],
  offered: 'yes', offered_evidence: null, next_cycle_note: null, next_cycle_evidence: null, other_dates: [], requirements: [], scores: [], changes: [], tie: null, tie_owner: null, siblings: [],
}
const API = {
  '/api/scholarships': { rows: [row], scores_outdated: false, semantic: false },
  '/api/scholarships/7': detail,
  '/api/scholarships/7/seen': {},
  '/api/events': [{ id: 1, kind: 'change', title: 'Sample Scholarship', scholarship_id: 7, lines: ['截止日有變'], url: 'https://www.example.org/apply', status: 'sent', created_at: '2026-12-16T00:12:00Z', sent_at: null }],
  '/api/profile': { nationality: 'FR', target_degree: 'master', current_major: null, target_fields: ['範例領域'], target_countries: ['FR'], version: 1, updated_at: '2026-12-01T00:00:00Z' },
  '/api/profile/countries': [{ code: 'FR', name: '法國' }],
  '/api/settings': { notify_threshold: 60, monthly_cap_ntd: 500, cap_limit_ntd: 7000, breaker: { open: false, reason: null, opened_at: null } },
  '/api/settings/review': [],
  '/api/discovery/sources': [],
  '/api/costs': { month_ntd: 1, cap_ntd: 500, by_feature: [], by_day: [] },
  '/api/agent-runs': [],
}

let browser, visitorApp, ownerApp
before(async () => {
  visitorApp = await serveBuiltApp({ ...API, '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' } })
  ownerApp = await serveBuiltApp({ ...API, '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' } })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  visitorApp?.close()
  ownerApp?.close()
})

test('手機寬度：每一頁的連結與按鈕都至少 44px 高', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  const small = []
  for (const url of [...VISITOR_PAGES.map((path) => visitorApp.url + path), ...OWNER_PAGES.map((path) => ownerApp.url + path)]) {
    await page.goto(url, { waitUntil: 'networkidle' })
    // 登機證卡片（article）裡的標題連結不算：整張卡片都能點
    const found = await page.locator('a:visible, button:visible, summary:visible').evaluateAll((all) =>
      all.filter((item) => !item.closest('article') && item.getBoundingClientRect().height < 44).map((item) => item.innerText || item.getAttribute('aria-label')),
    )
    small.push(...found.map((name) => `${new URL(url).pathname}：${name}`))
  }
  assert.deepEqual(small, [])
  await page.close()
})

test('首頁的搜尋框用鍵盤選到時，外框看得出來', async () => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 800 } })
  await page.goto(visitorApp.url, { waitUntil: 'networkidle' })
  const form = page.locator('form', { has: page.getByRole('searchbox', { name: '搜尋獎學金' }) })
  const shadow = () => form.evaluate((item) => getComputedStyle(item).boxShadow)
  const before = await shadow()
  await page.getByRole('searchbox', { name: '搜尋獎學金' }).focus()
  assert.notEqual(await shadow(), before)
  await page.close()
})

test('首頁的搜尋框：點白色框的上緣也能開始打字', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(visitorApp.url, { waitUntil: 'networkidle' })
  const box = page.getByRole('searchbox', { name: '搜尋獎學金' })
  const form = await page.locator('form', { has: box }).boundingBox()
  const input = await box.boundingBox()
  // 白色框有 60px 高；點在框的最上面 6px 處（文字的正上方），也要能選到輸入框
  await page.mouse.click(input.x + 20, form.y + 6)
  assert.equal(await box.evaluate((item) => document.activeElement === item), true)
  await page.close()
})

test('分頁小圖示：首頁指定的圖示網址真的回傳 SVG 圖片', async () => {
  const page = await browser.newPage()
  await page.goto(visitorApp.url, { waitUntil: 'networkidle' })
  const icons = await page.locator('link[rel="icon"]').evaluateAll((all) => all.map((item) => item.getAttribute('href')))
  assert.equal(icons.length, 1, '首頁要有一個 <link rel="icon">')
  const [href] = icons
  // 只看 200 不夠：找不到的檔案伺服器會回首頁（text/html），所以要確認內容類型
  const response = await fetch(new URL(href, visitorApp.url))
  assert.equal(response.status, 200)
  assert.equal(response.headers.get('content-type'), 'image/svg+xml')
  await page.close()
})
