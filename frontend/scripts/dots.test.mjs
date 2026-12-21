// 訪客區的點陣背景（issue #103）：對建置好的網頁，用真的 Chrome。先跑 npm run build。
// 點陣畫在 <canvas class="dot-grid"> 上；「點有沒有動」用畫布的像素來比，等待一律用 waitForFunction 等到條件成立。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const VISITOR_PAGES = ['', 'scholarships', 'scholarships/7', 'about', 'no-such-page']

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
  '/api/events': [],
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

// 頁面上每張點陣畫布：在不在首頁大圖裡、有沒有畫出點（不透明的像素有幾個）、螢幕閱讀器略過、不接收滑鼠
const dotGrids = (page) =>
  page.locator('canvas.dot-grid').evaluateAll((canvases) =>
    canvases.map((canvas) => {
      const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height)
      let painted = 0
      for (let index = 3; index < data.length; index += 4) if (data[index] > 0) painted++
      const hero = canvas.closest('section')
      return {
        inHero: !!hero,
        // 大圖裡的點陣要在航線圖下面：在 DOM 裡排在 route-map 前面
        underRouteMap: hero ? !!(canvas.compareDocumentPosition(hero.querySelector('svg.route-map')) & Node.DOCUMENT_POSITION_FOLLOWING) : null,
        painted: painted > 100,
        hidden: canvas.getAttribute('aria-hidden') === 'true',
        pointerEvents: getComputedStyle(canvas).pointerEvents,
      }
    }),
  )

test('訪客區每一頁都有點陣背景（首頁大圖裡另有一層，在航線圖下面）；工作台沒有', async () => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 800 } })
  const background = { inHero: false, underRouteMap: null, painted: true, hidden: true, pointerEvents: 'none' }
  for (const path of VISITOR_PAGES) {
    await page.goto(visitorApp.url + path, { waitUntil: 'networkidle' })
    const expected = path === '' ? [background, { ...background, inHero: true, underRouteMap: true }] : [background]
    assert.deepEqual(await dotGrids(page), expected, `訪客 /${path}`)
  }
  for (const path of ['today', 'scholarships']) {
    await page.goto(ownerApp.url + path, { waitUntil: 'networkidle' })
    assert.equal(await page.locator('canvas.dot-grid').count(), 0, `工作台 /${path}`)
  }
  await page.close()
})

// 把畫布在畫面座標 (x, y) 附近 120×120 的像素記下來（存在頁面的 window 上），之後用 pixelsAre 和它比
const PATCH = 120
const remember = (page, selector, [x, y]) =>
  page.evaluate(({ selector, x, y, size }) => {
    const canvas = document.querySelector(selector)
    const box = canvas.getBoundingClientRect()
    const scale = canvas.width / box.width
    window.__patch = { selector, left: Math.round((x - box.left - size / 2) * scale), top: Math.round((y - box.top - size / 2) * scale), size: Math.round(size * scale) }
    const { left, top, size: side } = window.__patch
    // 只留透明度（每個像素第 4 個值）：點的顏色固定，動了的是位置與大小，看透明度就知道
    window.__before = Array.from(canvas.getContext('2d').getImageData(left, top, side, side).data.filter((_, index) => index % 4 === 3))
  }, { selector, x, y, size: PATCH })

// 兩次的透明度（0–255）差多少以內算「一樣」。不能要求完全一樣：Chrome 的畫布被 getImageData 讀過幾次後，
// 會從 GPU 改用 CPU 畫，同樣的點邊緣會差一點（實測最多差 6）。被推開的點差約 37，所以 16 仍分得出來
const TOLERANCE = 16

// 等到那一塊像素「和記下來的不同」（same = false）或「一樣」（same = true）；5 秒內沒等到就失敗
const pixelsAre = async (page, same) => {
  const ok = await page
    .waitForFunction(({ same, tolerance }) => {
      const { selector, left, top, size } = window.__patch
      const now = document.querySelector(selector).getContext('2d').getImageData(left, top, size, size).data
      const equal = window.__before.every((alpha, index) => Math.abs(now[index * 4 + 3] - alpha) <= tolerance)
      return equal === same
    }, { same, tolerance: TOLERANCE }, { timeout: 5000, polling: 50 })
    .then(() => true, (error) => {
      if (error.name !== 'TimeoutError') throw error
      return false
    })
  return ok
}

test('滑鼠移過去，附近的點被推開；移走後回到原本的樣子（一般頁面與首頁大圖）', async () => {
  for (const [path, selector] of [['about', 'canvas.dot-grid'], ['', 'section canvas.dot-grid']]) {
    const page = await browser.newPage({ viewport: { width: 1024, height: 800 } })
    await page.goto(visitorApp.url + path, { waitUntil: 'networkidle' })
    const center = [500, 300]
    await page.mouse.move(10, 790) // 先停在很遠的地方
    await remember(page, selector, center)
    await page.mouse.move(...center)
    assert.ok(await pixelsAre(page, false), `/${path}：滑鼠附近的點沒有動`)
    await page.mouse.move(10, 790)
    assert.ok(await pixelsAre(page, true), `/${path}：滑鼠移走後點沒有回到原位`)
    await page.close()
  }
})

// 等瀏覽器再畫兩格畫面：點陣要動的話，這時已經動了
const twoFrames = (page) => page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))

test('系統設定減少動態效果時，滑鼠移過去點陣不變', async () => {
  for (const [path, selector] of [['about', 'canvas.dot-grid'], ['', 'section canvas.dot-grid']]) {
    const page = await browser.newPage({ viewport: { width: 1024, height: 800 }, reducedMotion: 'reduce' })
    await page.goto(visitorApp.url + path, { waitUntil: 'networkidle' })
    const center = [500, 300]
    await remember(page, selector, center)
    await page.mouse.move(...center)
    await twoFrames(page)
    // 滑鼠一直停在這裡：點要是被推開了，就永遠回不到記下來的樣子
    assert.ok(await pixelsAre(page, true), `/${path}：減少動態效果時點還是被推開了`)
    await page.close()
  }
})

// 手機：有觸控、沒有滑鼠
const PHONE = { viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true }

test('手機寬度：手指點一下，那裡的點被推開一次，再回到原位', async () => {
  const page = await browser.newPage(PHONE)
  await page.goto(`${visitorApp.url}about`, { waitUntil: 'networkidle' })
  const spot = [187, 400]
  await remember(page, 'canvas.dot-grid', spot)
  await page.touchscreen.tap(...spot)
  assert.ok(await pixelsAre(page, false), '點一下之後附近的點沒有動')
  assert.ok(await pixelsAre(page, true), '點一下之後點沒有回到原位')
  await page.close()
})

test('手機寬度：點陣與頁面都沒有 touch-action: none，手指往上滑頁面捲得動', async () => {
  const page = await browser.newPage(PHONE)
  for (const path of VISITOR_PAGES) {
    await page.goto(visitorApp.url + path, { waitUntil: 'networkidle' })
    // 從點陣畫布往上一路到 html，每一層的 touch-action 都不是 none
    const blocked = await page.locator('canvas.dot-grid').evaluateAll((canvases) =>
      canvases.flatMap((canvas) => {
        const found = []
        for (let element = canvas; element; element = element.parentElement) {
          if (getComputedStyle(element).touchAction === 'none') found.push(element.tagName)
        }
        return found
      }),
    )
    assert.deepEqual(blocked, [], `/${path}`)
  }
  // 關於頁比手機畫面高：用 Chrome 的觸控事件模擬一根手指（按下 → 分 10 步往上移 400px → 放開），
  // 和真的手指一樣經過瀏覽器的觸控流程，touch-action: none 或擋掉的觸控事件都會讓頁面捲不動。
  // 不用 Input.synthesizeScrollGesture：它在 CI 的 Linux Chrome 上不會捲動
  await page.goto(`${visitorApp.url}about`, { waitUntil: 'networkidle' })
  const cdp = await page.context().newCDPSession(page)
  const touch = (type, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: y === undefined ? [] : [{ x: 187, y }] })
  await touch('touchStart', 600)
  for (let step = 1; step <= 10; step++) await touch('touchMove', 600 - step * 40)
  await touch('touchEnd')
  await page.waitForFunction(() => window.scrollY > 100, undefined, { timeout: 5000 })
  await page.close()
})

// 畫布上看得見的點（透明度 > 20 的像素）平均有多亮：0 是黑、255 是白
const dotBrightness = (page) =>
  page.locator('canvas.dot-grid').first().evaluate((canvas) => {
    const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height)
    let [sum, count] = [0, 0]
    for (let index = 0; index < data.length; index += 4) {
      if (data[index + 3] > 20) [sum, count] = [sum + (data[index] + data[index + 1] + data[index + 2]) / 3, count + 1]
    }
    return sum / count
  })

test('切換深淺色時，點的顏色跟著換（淺色底上是深色點，深色底上是淺色點）', async () => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 800 }, colorScheme: 'light' })
  await page.goto(`${visitorApp.url}about`, { waitUntil: 'networkidle' })
  const light = await dotBrightness(page)
  assert.ok(light < 128, `淺色模式的點平均亮度 ${light}`)
  // 網頁開著時系統改成深色（main.tsx 會加上 .dark）
  await page.emulateMedia({ colorScheme: 'dark' })
  const dark = await page
    .waitForFunction(() => {
      const canvas = document.querySelector('canvas.dot-grid')
      const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height)
      let [sum, count] = [0, 0]
      for (let index = 0; index < data.length; index += 4) {
        if (data[index + 3] > 20) [sum, count] = [sum + (data[index] + data[index + 1] + data[index + 2]) / 3, count + 1]
      }
      return sum / count > 128
    }, undefined, { timeout: 5000, polling: 100 })
    .then(() => true, (error) => {
      if (error.name !== 'TimeoutError') throw error
      return false
    })
  assert.ok(dark, `切到深色後，點的平均亮度還是 ${await dotBrightness(page)}`)
  await page.close()
})

test('效能：滑鼠動時才跑動畫迴圈，點都停下來後迴圈也停（requestAnimationFrame 不再被呼叫）', async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  // 在網頁的程式執行前，把 requestAnimationFrame 包一層，數它被呼叫幾次
  await page.addInitScript(() => {
    window.__frames = 0
    const original = window.requestAnimationFrame.bind(window)
    window.requestAnimationFrame = (callback) => {
      window.__frames++
      return original(callback)
    }
  })
  await page.goto(visitorApp.url, { waitUntil: 'networkidle' })
  const frames = () => page.evaluate(() => window.__frames)
  const before = await frames()
  await page.mouse.move(700, 300)
  await page.mouse.move(10, 890)
  await page.waitForFunction((before) => window.__frames > before, before, { timeout: 5000 })
  // 每 300ms 看一次，直到兩次之間完全沒有被呼叫；迴圈一直不停就等到逾時而失敗
  await page.waitForFunction(() => {
    const same = window.__frames === window.__lastFrames
    window.__lastFrames = window.__frames
    return same
  }, undefined, { timeout: 5000, polling: 300 })
  await page.close()
})

test('375、768、1440 寬，淺色與深色，訪客各頁都沒有水平捲軸、沒有 console 錯誤', async () => {
  const problems = []
  for (const colorScheme of ['light', 'dark']) {
    for (const width of [375, 768, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 }, colorScheme })
      page.on('console', (message) => {
        // 測試的假後端沒準備的 API 回 404，瀏覽器會記一筆載入失敗，那不是網頁的錯
        if (message.type() === 'error' && !message.text().includes('404')) problems.push(`${colorScheme} ${width}px ${page.url()}：${message.text()}`)
      })
      page.on('pageerror', (error) => problems.push(`${colorScheme} ${width}px ${page.url()}：${error.message}`))
      for (const path of VISITOR_PAGES) {
        await page.goto(visitorApp.url + path, { waitUntil: 'networkidle' })
        await page.mouse.move(width / 2, 300) // 讓點陣動一下，動的時候也不能出錯
        const scrolls = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
        if (scrolls) problems.push(`${colorScheme} ${width}px /${path}：有水平捲軸`)
      }
      await page.close()
    }
  }
  assert.deepEqual(problems, [])
})
