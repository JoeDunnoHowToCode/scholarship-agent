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

// 100 筆，剩 1～100 天：用來測分批顯示與上一頁
const MANY = Array.from({ length: 100 }, (_, index) => row(index + 1, index + 1))

let browser, app, bigApp
before(async () => {
  bigApp = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    '/api/scholarships': { rows: MANY, scores_outdated: false, semantic: false },
  })
  app = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    // 後端給的順序故意打亂；30 天剛好落在「30 天內」，91 天落在「之後」，「3 個月內」這組是空的
    '/api/scholarships': { rows: [row(1, 120), row(2, 30), row(3, null), row(4, 5), row(5, 91)], scores_outdated: false, semantic: false },
  })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
  bigApp?.close()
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

test('沒有搜尋字時依截止日分組（標題含筆數、空組不顯示、組內近的在前）；有搜尋字時不分組', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const groupNames = /30 天內截止|3 個月內截止|之後|還沒有截止日/
  await page.goto(`${app.url}scholarships`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Grant 01' }).waitFor()
  // 依畫面順序列出分組標題（h2）與卡片標題（h3）
  const outline = await page.locator('main h2, main h3').evaluateAll((all) => all.map((item) => `${item.tagName}:${item.textContent}`))
  assert.deepEqual(outline, [
    'H2:30 天內截止（2）', 'H3:Grant 04', 'H3:Grant 02',
    'H2:之後（2）', 'H3:Grant 05', 'H3:Grant 01',
    'H2:還沒有截止日（1）', 'H3:Grant 03',
  ])

  await page.goto(`${app.url}scholarships?q=Grant`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Grant 01' }).waitFor()
  assert.equal(await page.locator('main h2', { hasText: groupNames }).count(), 0)
  await page.close()
})

test('一開始只有 20 張卡；按「再顯示 20 筆」會變多', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  await page.goto(`${bigApp.url}scholarships`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Grant 01' }).waitFor()
  const first = { cards: await page.locator('main article').count(), shown: await page.getByText('已顯示 20 / 100 筆').count() }
  assert.deepEqual(first, { cards: 20, shown: 1 })
  // 用鍵盤按（這顆按鈕本來就是給鍵盤與螢幕閱讀器用的）。不用滑鼠點：點之前按鈕被捲進畫面會觸發自動載入，
  // 新卡片插在按鈕上方把它推走，Playwright 一直重捲、重試，連續載入到 100 張按鈕消失就逾時（#124）。
  // 聚焦後就算按鈕被推走，焦點還在按鈕上，Enter 一定按得到。
  await page.getByRole('button', { name: '再顯示 20 筆' }).press('Enter')
  // 按下去之後卡片要變多（聚焦時按鈕捲進畫面也可能觸發自動載入，所以只要求至少 40 張）
  await page.waitForFunction(() => document.querySelectorAll('main article').length >= 40, null, { timeout: 3000 })
  await page.close()
})

test('捲到底會自動變成 40 張', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  await page.goto(`${bigApp.url}scholarships`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Grant 01' }).waitFor()
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await page
    .waitForFunction(() => document.querySelectorAll('main article').length === 40, null, { timeout: 3000 })
    .catch(async () => assert.fail(`捲到底 3 秒後有 ${await page.locator('main article').count()} 張卡，應該是 40 張`))
  await page.close()
})

test('捲到第 30 張、點進詳細頁、按上一頁後，第 30 張還在畫面上', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${bigApp.url}scholarships`, { waitUntil: 'networkidle' })
  await page.getByRole('link', { name: 'Grant 01' }).waitFor()
  // 捲到底讓第 21～40 張出現，再把第 30 張捲進畫面
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  const card30 = page.getByRole('link', { name: 'Grant 30', exact: true })
  await card30.scrollIntoViewIfNeeded()
  await card30.click()
  await page.waitForURL(/\/scholarships\/30$/)
  await page.goBack()
  // 第 30 張的標題要在畫面裡（上緣在 0～812px 之間）
  await page
    .waitForFunction(() => {
      const title = [...document.querySelectorAll('main h3')].find((item) => item.textContent === 'Grant 30')
      const top = title?.getBoundingClientRect().top
      return top !== undefined && top >= 0 && top < window.innerHeight
    }, null, { timeout: 3000 })
    .catch(async () => {
      const cards = await page.locator('main article').count()
      const scrollY = await page.evaluate(() => window.scrollY)
      assert.fail(`上一頁後第 30 張不在畫面上（有 ${cards} 張卡，捲動位置 ${scrollY}px）`)
    })
  await page.close()
})

test('375、768、1440 寬，淺色與深色，有分組標題與「再顯示」按鈕時都沒有水平捲軸', async () => {
  const problems = []
  for (const colorScheme of ['light', 'dark']) {
    for (const width of [375, 768, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 }, colorScheme })
      await page.goto(`${bigApp.url}scholarships`, { waitUntil: 'networkidle' })
      await page.getByRole('button', { name: '再顯示 20 筆' }).waitFor()
      const { content, visible } = await page.evaluate(() => ({ content: document.documentElement.scrollWidth, visible: document.documentElement.clientWidth }))
      if (content > visible) problems.push(`${colorScheme} ${width}px：內容寬 ${content}px`)
      await page.close()
    }
  }
  assert.deepEqual(problems, [])
})
