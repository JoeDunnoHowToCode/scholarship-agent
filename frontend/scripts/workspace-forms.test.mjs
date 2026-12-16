// 個人資料、設定、紀錄頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
// 全部是虛構的資料，API 也是假的：不會讀到或存到真的個人資料。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

// 故意放很長的名稱與網址，確認不會把版面撐寬
const LONG_URL = 'https://www.example.org/a/very/long/path/without/any/break/international-scholarship-programme-2027'
const FAKE_API = {
  '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' },
  '/api/profile': { nationality: 'FR', target_degree: 'master', current_major: '範例科系', target_fields: ['範例領域一', '範例領域二'], target_countries: ['DE'], version: 1, updated_at: '2026-12-01T00:00:00Z' },
  '/api/profile/countries': [{ code: 'FR', name: '法國' }, { code: 'DE', name: '德國' }],
  '/api/settings': { notify_threshold: 60, monthly_cap_ntd: 500, cap_limit_ntd: 7000, breaker: { open: true, reason: '達到每月上限', opened_at: '2026-12-16T00:00:00Z' } },
  '/api/settings/review': [{ source_id: 5, name: '範例網頁', url: LONG_URL, evidence: 'Sample text.', check: 'not_supported' }],
  '/api/discovery/sources': [{ id: 1, name: 'Sample International Postgraduate Scholarship Foundation', url: LONG_URL, status: 'approved', enabled: true, review_note: null, created_at: '2026-12-01T00:00:00Z', decided_at: null, scholarships: 2 }],
  '/api/costs': { month_ntd: 123.45, cap_ntd: 500, by_feature: [{ feature: 'extract', calls: 20, ntd: 100 }], by_day: [{ day: '2026-12-16', ntd: 3.2 }] },
  '/api/agent-runs': [{ id: 1, task: 'search', target: LONG_URL, started_at: '2026-12-16T00:00:00Z', result: 'done', steps: 4, ntd: 1.5, final_text: `找到 ${LONG_URL}` }],
  '/api/agent-runs/1/steps': [{ number: 1, kind: 'tool', tool: 'read_page', args: { url: LONG_URL }, summary: LONG_URL, full_text: null }],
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

test('個人資料、設定、紀錄頁在四種寬度都沒有水平捲軸', async () => {
  for (const path of ['profile', 'settings', 'logs']) assert.deepEqual(await checkLayout(browser, `${app.url}${path}`), [], path)
})

test('手機寬度：按鈕、連結、輸入框至少 44px 高；開關的點擊範圍也是', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  for (const path of ['profile', 'settings', 'logs']) {
    await page.goto(`${app.url}${path}`, { waitUntil: 'networkidle' })
    // 開關本身比較小，但外面的標籤整塊都能按，所以量標籤（label 裡有開關的）
    const small = await page.locator('main a, main button, main input:not([aria-hidden="true"]), main label:has([role="switch"])').evaluateAll((all) =>
      all.filter((item) => item.getBoundingClientRect().height < 44).map((item) => item.outerHTML.slice(0, 120)),
    )
    assert.deepEqual(small, [], path)
  }
  await page.close()
})

test('手機寬度：打開「看每一步」後，長網址不會把頁面撐寬', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${app.url}logs`, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: '看每一步' }).click()
  await page.getByText('第 1 步').waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), true)
  await page.close()
})

test('按開關旁邊的文字也會切換，而且只送出一次', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  const sent = []
  page.on('request', (request) => request.method() === 'PATCH' && sent.push(request.postData()))
  await page.goto(`${app.url}settings`, { waitUntil: 'networkidle' })
  await page.getByText('檢查中').click()
  await page.waitForLoadState('networkidle')
  assert.deepEqual(sent, ['{"enabled":false}'])
  await page.close()
})
