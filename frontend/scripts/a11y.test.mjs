// 無障礙小修（issue #110）：下拉選單的名稱、分頁標題、標題層級。對建置好的網頁用真的 Chrome 檢查；先跑 npm run build。
// 螢幕閱讀器唸的名稱要看瀏覽器算出來的結果，假的頁面（jsdom）算得不完整，所以放在這裡。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const row = (id, name) => ({
  id, name, name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'], status: 'active',
  stale: false, next_deadline: '2027-01-08T09:59:00Z', deadline_line: '2026-10-01 → 2027-01-08（開放中）', no_date_text: null, score: null,
  category: null, group: null, time_reason: null, unclear: [], failed: [], amount_headline: '每月 €1,000', official_url: null, has_unseen_changes: false,
})
const VISITOR_API = {
  '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
  '/api/scholarships': { rows: [row(1, 'Sample Scholarship')], scores_outdated: false, semantic: false },
}

let browser, visitorApp
before(async () => {
  visitorApp = await serveBuiltApp(VISITOR_API)
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  visitorApp?.close()
})

test('列表頁的篩選欄位都有唸得出來的名稱', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  await page.goto(`${visitorApp.url}scholarships`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Sample Scholarship' }).waitFor()
  const found = {
    留學國家: await page.getByRole('combobox', { name: '留學國家', exact: true }).count(),
    截止日期從: await page.getByLabel('截止日期從', { exact: true }).count(),
    截止日期到: await page.getByLabel('截止日期到', { exact: true }).count(),
    顯示已封存: await page.getByRole('switch', { name: '顯示已封存', exact: true }).count(),
  }
  assert.deepEqual(found, { 留學國家: 1, 截止日期從: 1, 截止日期到: 1, 顯示已封存: 1 })
  await page.close()
})
