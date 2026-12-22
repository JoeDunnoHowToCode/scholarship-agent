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
// 詳細頁的最少資料（清單都是空的）
const detail = (id, name, name_zh) => ({
  id, has_unseen_changes: false, name, name_zh, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'], fields: [],
  coverage: null, amount: null, amounts: [], deadline_line: null, amount_headline: null, language_requirements: null, other_eligibility: null,
  how_to_apply: 'unclear', how_to_apply_evidence: null, how_to_apply_check: null, no_date_text: null, nationality_groups: [], nationality_scope: 'unclear',
  nationalities: [], nationality_conditions: null, nationality_evidence: null, nationality_check: null, degrees_evidence: null, degrees_check: null,
  official_url: null, status: 'active', stale: false, last_verified_at: null, categories: [], cycles: [], summary: [], offered: 'unclear',
  offered_evidence: null, next_cycle_note: null, next_cycle_evidence: null, other_dates: [], requirements: [], scores: [], changes: [], tie: null, tie_owner: null, siblings: [],
})
const VISITOR_API = {
  '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
  '/api/scholarships': { rows: [row(1, 'Sample Scholarship'), row(2, 'English Only Grant')], scores_outdated: false, semantic: false },
  '/api/scholarships/1': detail(1, 'Sample Scholarship', '範例獎學金'),
  '/api/scholarships/2': detail(2, 'English Only Grant', null),
}
// 管理員：列表有評過分的資料（才會出現分組標題）；其他 API 沒準備（回 404）也沒關係，工作台各頁只檢查標題
const ADMIN_API = {
  '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' },
  '/api/scholarships': { rows: [{ ...row(1, 'Sample Scholarship'), score: 80, group: 'pass' }], scores_outdated: false, semantic: false },
}

let browser, visitorApp, adminApp
before(async () => {
  visitorApp = await serveBuiltApp(VISITOR_API)
  adminApp = await serveBuiltApp(ADMIN_API)
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  visitorApp?.close()
  adminApp?.close()
})

// 等分頁標題變成 want（最多 3 秒），回傳「實際標題（<title> 有幾個）」；沒等到也照實回傳，讓斷言列出差在哪
async function tabTitle(page, want) {
  await page.waitForFunction((title) => document.title === title, want, { timeout: 3000 }).catch(() => {})
  return page.evaluate(() => `${document.title}（${document.querySelectorAll('title').length} 個 title）`)
}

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

test('每一頁的分頁標題是「<頁面名稱> · 留學獎學金」，而且只有一個 <title>', async () => {
  const page = await browser.newPage()
  const pages = {
    [visitorApp.url]: '留學獎學金',
    [`${visitorApp.url}scholarships`]: '獎學金 · 留學獎學金',
    [`${visitorApp.url}scholarships/1`]: '範例獎學金 · 留學獎學金', // 有中文名稱用中文名稱
    [`${visitorApp.url}scholarships/2`]: 'English Only Grant · 留學獎學金', // 沒有就用原名
    [`${visitorApp.url}about`]: '關於 · 留學獎學金',
    [`${visitorApp.url}no-such-page`]: '找不到這個頁面 · 留學獎學金',
    [`${adminApp.url}today`]: '今天 · 留學獎學金',
    [`${adminApp.url}scholarships`]: '獎學金 · 留學獎學金',
    [`${adminApp.url}ask`]: '問答 · 留學獎學金',
    [`${adminApp.url}notifications`]: '通知 · 留學獎學金',
    [`${adminApp.url}profile`]: '個人資料 · 留學獎學金',
    [`${adminApp.url}settings`]: '設定 · 留學獎學金',
    [`${adminApp.url}logs`]: '紀錄 · 留學獎學金',
  }
  const actual = {}
  for (const url of Object.keys(pages)) {
    await page.goto(url)
    actual[url] = await tabTitle(page, pages[url])
  }
  const expected = Object.fromEntries(Object.entries(pages).map(([url, title]) => [url, `${title}（1 個 title）`]))
  assert.deepEqual(actual, expected)
  await page.close()
})

test('從列表點進詳細頁再按上一頁，分頁標題跟著換', async () => {
  const page = await browser.newPage()
  await page.goto(`${visitorApp.url}scholarships`)
  const steps = [await tabTitle(page, '獎學金 · 留學獎學金')]
  await page.getByRole('link', { name: 'Sample Scholarship' }).first().click()
  steps.push(await tabTitle(page, '範例獎學金 · 留學獎學金'))
  await page.goBack()
  steps.push(await tabTitle(page, '獎學金 · 留學獎學金'))
  assert.deepEqual(steps, ['獎學金 · 留學獎學金（1 個 title）', '範例獎學金 · 留學獎學金（1 個 title）', '獎學金 · 留學獎學金（1 個 title）'])
  await page.close()
})

test('首頁與列表頁的標題層級沒有跳級（h1 → h2 → h3）', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const jumps = {}
  // 訪客的首頁、列表；管理員的列表有分組標題，依截止日排時沒有分組
  for (const url of [visitorApp.url, `${visitorApp.url}scholarships`, `${adminApp.url}scholarships`, `${adminApp.url}scholarships?sort=deadline`]) {
    await page.goto(url)
    await page.getByRole('link', { name: 'Sample Scholarship' }).first().waitFor()
    // 依序列出所有標題，找出比前一個深兩層以上的（例如 h1 後面直接 h3）
    jumps[url] = await page.locator('h1, h2, h3, h4, h5, h6').evaluateAll((headings) =>
      headings.flatMap((heading, index) => {
        const level = Number(heading.tagName[1])
        const previous = index === 0 ? 0 : Number(headings[index - 1].tagName[1])
        return level > previous + 1 ? [`h${previous} → h${level}「${heading.textContent}」`] : []
      }),
    )
  }
  assert.deepEqual(jumps, Object.fromEntries(Object.keys(jumps).map((url) => [url, []])))
  await page.close()
})
