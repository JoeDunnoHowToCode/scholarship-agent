// 首頁與列表頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
// 假的頁面（jsdom）不會排版，也不知道系統的動畫偏好，所以這幾項放在這裡而不是 npm test。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

const row = (id, name) => ({
  id, name, name_zh: null, provider: 'Sample Organisation With A Fairly Long Name', countries: [{ code: 'FR', name: '法國' }],
  degrees: ['master', 'phd'], status: 'active', stale: false, next_deadline: '2027-01-08T09:59:00Z',
  deadline_line: '2026-10-01 → 2027-01-08（開放中，截止日要再看官網確認）', no_date_text: null, score: null, category: null, group: null,
  time_reason: null, unclear: [], failed: [], amount_headline: '每月 €1,200 起，另補助機票與保險', official_url: null, has_unseen_changes: false,
})
// 訪客；名稱故意有一筆很長，確認不會把版面撐寬
const FAKE_API = {
  '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
  '/api/scholarships': {
    rows: [row(1, 'Sample Excellence Scholarship'), row(2, 'Sample International Postgraduate Research Excellence Scholarship Programme For Outstanding Students')],
    scores_outdated: false, semantic: false,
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

test('首頁與列表頁在四種寬度都沒有水平捲軸', async () => {
  assert.deepEqual(await checkLayout(browser, app.url), [])
  assert.deepEqual(await checkLayout(browser, `${app.url}scholarships`), [])
})

// 卡片左邊（內容）與右邊（票根）的位置
const cardParts = async (width) => {
  const page = await browser.newPage({ viewport: { width, height: 900 } })
  await page.goto(`${app.url}scholarships`, { waitUntil: 'networkidle' })
  const [main, stub] = await page.locator('article').first().locator(':scope > div').evaluateAll((parts) => parts.map((part) => part.getBoundingClientRect().toJSON()))
  await page.close()
  return { main, stub }
}

test('桌機寬度：票根在卡片右側', async () => {
  const { main, stub } = await cardParts(1024)
  assert.ok(stub.left >= main.right, `票根左邊在 ${stub.left}px，內容右邊在 ${main.right}px`)
})

test('手機寬度：票根移到卡片下方', async () => {
  const { main, stub } = await cardParts(375)
  assert.ok(stub.top >= main.bottom, `票根上邊在 ${stub.top}px，內容下邊在 ${main.bottom}px`)
})

// 四條航線各自有沒有設定飛行動畫（只看畫面上顯示的那一張圖）
const routeAnimations = async (reducedMotion) => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 900 }, reducedMotion })
  await page.goto(app.url, { waitUntil: 'networkidle' })
  const names = await page.locator('section svg:visible .route-line').evaluateAll((lines) => lines.map((line) => getComputedStyle(line).animationName.split(', ')[0]))
  await page.close()
  return names
}

test('航線載入時四條都會畫出來；系統設定減少動態效果時不播', async () => {
  assert.deepEqual(await routeAnimations('no-preference'), Array(4).fill('draw-route'))
  assert.deepEqual(await routeAnimations('reduce'), Array(4).fill('none'))
})

test('首頁的大圖：寬螢幕顯示橫式那一張，手機顯示直式那一張', async () => {
  for (const [width, wide] of [[1024, true], [375, false]]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } })
    await page.goto(app.url, { waitUntil: 'networkidle' })
    // 每張圖的座標範圍（viewBox 的寬與高）：寬大於高就是橫式
    const shown = await page.locator('section svg:visible').evaluateAll((all) => all.map((svg) => svg.viewBox.baseVal.width > svg.viewBox.baseVal.height))
    assert.deepEqual(shown, [wide])
    await page.close()
  }
})

test('首頁的大圖不裁切：手機與桌機寬度，五個城市名都在大圖區裡面', async () => {
  for (const width of [375, 768, 1440]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } })
    await page.goto(app.url, { waitUntil: 'networkidle' })
    const outside = await page.locator('section svg:visible text').evaluateAll((labels) => {
      const hero = labels[0].closest('section').getBoundingClientRect()
      return labels
        .filter((label) => {
          const box = label.getBoundingClientRect()
          return box.left < hero.left || box.right > hero.right || box.top < hero.top || box.bottom > hero.bottom
        })
        .map((label) => label.textContent)
    })
    assert.deepEqual(outside, [], `寬度 ${width}px 時這些城市名超出大圖區`)
    await page.close()
  }
})

// 開首頁，回傳分頁。下面幾個測試都從這裡開始
const openHome = async (options = {}) => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 900 }, ...options })
  await page.goto(app.url, { waitUntil: 'networkidle' })
  return page
}

// 讀的是動畫設定好的延遲，不是量時間，所以電腦再忙結果都一樣
test('打開首頁，四條航線依序出發，每 0.4 秒一條，每條飛 1.2 秒', async () => {
  const page = await openHome()
  const flights = await page.locator('section svg:visible .route-line').evaluateAll((lines) =>
    lines.map((line) => {
      const style = getComputedStyle(line)
      return [style.animationDelay, style.animationDuration].map((value) => value.split(', ')[0])
    }),
  )
  assert.deepEqual(flights, [['0s', '1.2s'], ['0.4s', '1.2s'], ['0.8s', '1.2s'], ['1.2s', '1.2s']])
  await page.close()
})
