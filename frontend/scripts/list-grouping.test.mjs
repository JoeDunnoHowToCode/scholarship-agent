// 列表分組（issue #113）：預設只看開放中、依截止日分組、往下滑自動載入、上一頁回到原處。
// 對建置好的網頁用真的 Chrome 檢查（捲動、IntersectionObserver 要真的瀏覽器才算得準）；先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

// 台灣時間的今天往後加幾天，格式 2026-12-20（和卡片上的「剩 N 天」用同一個今天）
const taipeiDay = (days) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Taipei' }).format(new Date(Date.now() + days * 86_400_000))

// 一筆列表資料；days 是剩幾天截止，null 表示沒有截止日
const row = (id, days) => ({
  id, name: `Grant ${String(id).padStart(2, '0')}`, name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'],
  status: 'active', stale: false, next_deadline: days === null ? null : `${taipeiDay(days)}T09:59:00Z`,
  deadline_line: days === null ? null : `${taipeiDay(-30)} → ${taipeiDay(days)}（開放中）`, no_date_text: days === null ? '官網沒寫申請日期' : null,
  score: null, category: null, group: null, time_reason: null, unclear: [], failed: [], amount_headline: '每月 €1,000', official_url: null, has_unseen_changes: false,
})

let browser, app
before(async () => {
  app = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    '/api/scholarships': { rows: [row(1, 10)], scores_outdated: false, semantic: false },
  })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

test('沒有參數打開列表時「只看開放中」是開的；關掉後網址記得，重新整理後還是關的', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const requests = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname === '/api/scholarships') requests.push(url.search)
  })
  await page.goto(`${app.url}scholarships`, { waitUntil: 'networkidle' })
  const chip = page.getByRole('button', { name: '只看開放中' })
  const first = { pressed: await chip.getAttribute('aria-pressed'), askedOpenOnly: requests.some((search) => search.includes('open_only=true')) }

  await chip.click()
  await page.waitForURL((url) => url.search !== '')
  const url = new URL(page.url())
  requests.length = 0
  await page.reload({ waitUntil: 'networkidle' })
  const reloaded = { pressed: await chip.getAttribute('aria-pressed'), askedOpenOnly: requests.some((search) => search.includes('open_only=true')) }

  assert.deepEqual(first, { pressed: 'true', askedOpenOnly: true })
  assert.equal(url.searchParams.get('open'), '0')
  assert.deepEqual(reloaded, { pressed: 'false', askedOpenOnly: false })
  await page.close()
})
