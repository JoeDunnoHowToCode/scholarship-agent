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
  id, name: `Grant ${String(id).padStart(2, '0')}`, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master'],
  status: 'active', stale: false, next_deadline: days === null ? null : `${taipeiDay(days)}T09:59:00Z`,
  deadline_line: days === null ? null : `${taipeiDay(-30)} → ${taipeiDay(days)}（開放中）`, no_date_text: days === null ? '官網沒寫申請日期' : null,
  score: null, category: null, group: null, time_reason: null, unclear: [], failed: [], amount_headline: '每月 €1,000', official_url: null, funding_level: 'full_living', has_unseen_changes: false,
})

// 100 筆，剩 1～100 天：用來測分批顯示與上一頁
const MANY = Array.from({ length: 100 }, (_, index) => row(index + 1, index + 1))

let browser, app, bigApp
before(async () => {
  bigApp = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    // 搜 zzz 時什麼都找不到
    '/api/scholarships': (params) => ({ rows: params.get('q') === 'zzz' ? [] : MANY, scores_outdated: false, semantic: false, understood: null, alternatives: [] }),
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
  // 「只看開放中」在截止選單裡，要先點開
  const deadline = page.getByRole('button', { name: /^截止/ })
  const chip = page.getByRole('button', { name: '只看開放中' })
  await deadline.click()
  const first = { pressed: await chip.getAttribute('aria-pressed'), askedOpenOnly: requests.some((search) => search.includes('open_only=true')) }

  await chip.click()
  await page.waitForURL((url) => url.search !== '')
  const url = new URL(page.url())
  requests.length = 0
  await page.reload({ waitUntil: 'networkidle' })
  await deadline.click()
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

test('分組標題只在依截止日時出現：補助額度、最新收錄沒有；搜尋時改依截止日會有', async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const groups = page.locator('main h2', { hasText: /30 天內截止|3 個月內截止|之後|還沒有截止日/ })
  const seen = {}
  for (const query of ['', '?sort=funding', '?sort=newest', '?q=Grant&sort=deadline']) {
    await page.goto(`${app.url}scholarships${query}`)
    await page.getByRole('link', { name: 'Grant 01' }).waitFor()
    seen[query] = await groups.count()
  }
  assert.deepEqual(seen, { '': 3, '?sort=funding': 0, '?sort=newest': 0, '?q=Grant&sort=deadline': 3 })
  await page.close()
})

// 三種畫面：一般列表、每個選單都選了最長的字、篩到 0 筆。同一種配色的六種寬度同時開，省時間
const WIDTHS = [360, 375, 430, 768, 1280, 1440]
const VIEWS = ['', '?q=Grant&sort=deadline&region=europe&degree=master&full=1&tie=portable&open=1&soon=1', '?tie=school&q=zzz']
async function eachView(check) {
  const problems = []
  for (const colorScheme of ['light', 'dark']) {
    await Promise.all(WIDTHS.map(async (width) => {
      const page = await browser.newPage({ viewport: { width, height: 900 }, colorScheme })
      page.setDefaultTimeout(10_000)
      for (const view of VIEWS) {
        await page.goto(`${bigApp.url}scholarships${view}`, { waitUntil: 'networkidle' })
        await page.getByRole('combobox', { name: '地點' }).waitFor()
        await page.getByRole(...(view === '?tie=school&q=zzz' ? ['link', { name: '資工' }] : ['button', { name: '再顯示 20 筆' }])).waitFor()
        for (const problem of await check(page, width)) problems.push(`${colorScheme} ${width}px ${view}：${problem}`)
      }
      await page.close()
    }))
  }
  return problems
}

test('360、375、430、768、1280、1440 寬，淺色與深色，列表、搜尋中、0 筆時都沒有水平捲軸', async () => {
  const problems = await eachView(async (page) => {
    const { content, visible } = await page.evaluate(() => ({ content: document.documentElement.scrollWidth, visible: document.documentElement.clientWidth }))
    return content > visible ? [`內容寬 ${content}px`] : []
  })
  assert.deepEqual(problems, [])
})

test('篩選與排序的按鈕：至少 44px 高、整顆在畫面內、字沒有被切掉', async () => {
  const problems = await eachView((page, width) => page.evaluate((width) => {
    const buttons = [...document.querySelectorAll('[role="group"] button, [role="combobox"]')].filter((button) => button.offsetParent)
    if (buttons.length < 6) return [`只找到 ${buttons.length} 顆按鈕`]
    return buttons.flatMap((button) => {
      const box = button.getBoundingClientRect()
      // 量實際畫出來的字，不是估字數：字的左右要在按鈕的內距裡面
      const range = document.createRange()
      range.selectNodeContents(button)
      const text = range.getBoundingClientRect()
      const { paddingLeft, paddingRight } = getComputedStyle(button)
      const fits = text.left >= box.left + parseFloat(paddingLeft) - 1 && text.right <= box.right - parseFloat(paddingRight) + 1
      return box.height >= 44 && box.left >= 0 && box.right <= width && fits ? [] : [`${button.textContent} 高 ${box.height}、右邊 ${box.right}、字放得下 ${fits}`]
    })
  }, width))
  assert.deepEqual(problems, [])
})

test('360px 寬：打開的選單整塊在畫面內，裡面能按的至少 44px 高', async () => {
  const page = await browser.newPage({ viewport: { width: 360, height: 800 } })
  page.setDefaultTimeout(10_000)
  await page.goto(`${bigApp.url}scholarships`, { waitUntil: 'networkidle' })
  const problems = []
  for (const name of ['地點', '學位', '補助', '截止', '適用範圍', '排序']) {
    const trigger = name === '截止' ? page.getByRole('button', { name: /^截止/ }) : page.getByRole('combobox', { name })
    const panel = page.getByRole(name === '截止' ? 'dialog' : 'listbox')
    await trigger.click()
    await panel.waitFor()
    // 等展開的動畫停下來再量
    await panel.evaluate((element) => Promise.all(element.ownerDocument.getAnimations().map((animation) => animation.finished.catch(() => {}))))
    problems.push(...(await panel.evaluate((element, name) => {
      const box = element.getBoundingClientRect()
      const inside = box.left >= 0 && box.right <= innerWidth && element.scrollWidth <= element.clientWidth
      const small = [...element.querySelectorAll('[role="option"], button, input[type="date"]')].filter((item) => item.getBoundingClientRect().height < 44)
      return [...(inside ? [] : [`${name}：左 ${box.left}、右 ${box.right}`]), ...small.map((item) => `${name}：${item.textContent || item.id} 太矮`)]
    }, name)))
    await page.keyboard.press('Escape')
    await panel.waitFor({ state: 'hidden' })
  }
  assert.deepEqual(problems, [])
  await page.close()
})
