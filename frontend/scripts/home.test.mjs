// 首頁與列表頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
// 假的頁面（jsdom）不會排版，也不知道系統的動畫偏好，所以這幾項放在這裡而不是 npm test。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

const row = (id, name) => ({
  id, name, provider: 'Sample Organisation With A Fairly Long Name', countries: [{ code: 'FR', name: '法國' }],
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
  const names = await page.locator('section svg.route-map:visible .route-line').evaluateAll((lines) => lines.map((line) => getComputedStyle(line).animationName.split(', ')[0]))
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
    const shown = await page.locator('section svg.route-map:visible').evaluateAll((all) => all.map((svg) => svg.viewBox.baseVal.width > svg.viewBox.baseVal.height))
    assert.deepEqual(shown, [wide])
    await page.close()
  }
})

test('首頁的大圖不裁切：手機與桌機寬度，五個城市名都在大圖區裡面', async () => {
  for (const width of [375, 768, 1440]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } })
    await page.goto(app.url, { waitUntil: 'networkidle' })
    const outside = await page.locator('section svg.route-map:visible text').evaluateAll((labels) => {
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
  const flights = await page.locator('section svg.route-map:visible .route-line').evaluateAll((lines) =>
    lines.map((line) => {
      const style = getComputedStyle(line)
      return [style.animationDelay, style.animationDuration].map((value) => value.split(', ')[0])
    }),
  )
  assert.deepEqual(flights, [['0s', '1.2s'], ['0.4s', '1.2s'], ['0.8s', '1.2s'], ['1.2s', '1.2s']])
  await page.close()
})

// 把動畫停在「開始後第幾秒」，回傳四條亮橘線與四個亮橘城市點的不透明度（0 看不見，1 看得見）。
// 先把圖藏起來再顯示，動畫就從頭開始；接著在同一段程式裡暫停並指定時間，所以不必真的等，也不受電腦忙不忙影響
const opacityAt = (page, seconds) =>
  page.locator('section svg.route-map:visible').evaluate((svg, time) => {
    svg.style.display = 'none'
    svg.getBoundingClientRect()
    svg.style.display = ''
    for (const animation of svg.getAnimations({ subtree: true })) {
      animation.pause()
      animation.currentTime = time * 1000
    }
    const read = (selector) => [...svg.querySelectorAll(selector)].map((shape) => Number(getComputedStyle(shape).opacity))
    return { lines: read('.route-line'), dots: read('.route-dot') }
  }, seconds)

test('飛到之後亮橘線停 1 秒，再淡回虛線；城市點飛到時變亮橘，最後變回米白', async () => {
  const page = await openHome()
  // 巴黎（第一條）：0 秒出發，1.2 秒飛到，2.2 秒開始淡，2.8 秒看不見。斯德哥爾摩（第四條）1.2 秒才出發
  const flying = await opacityAt(page, 1.1)
  assert.deepEqual([flying.lines[0], flying.dots[0], flying.lines[3]], [1, 0, 0], '1.1 秒：巴黎還在飛，斯德哥爾摩還沒出發')
  const arrived = await opacityAt(page, 2.1)
  assert.deepEqual([arrived.lines[0], arrived.dots[0]], [1, 1], '2.1 秒：巴黎飛到了，還沒開始淡')
  const fading = await opacityAt(page, 2.5)
  assert.ok(fading.lines[0] > 0 && fading.lines[0] < 1, `2.5 秒：巴黎正在淡，不透明度是 ${fading.lines[0]}`)
  assert.deepEqual(await opacityAt(page, 10), { lines: [0, 0, 0, 0], dots: [0, 0, 0, 0] }, '全部播完')
  // 虛線還在
  const tracks = await page.locator('section svg.route-map:visible g[stroke-dasharray] path').evaluateAll((lines) => lines.map((line) => getComputedStyle(line).opacity))
  assert.deepEqual(tracks, ['1', '1', '1', '1'])
  await page.close()
})

test('減少動態效果時不播動畫，四條亮橘線與城市點直接看得到', async () => {
  const page = await openHome({ reducedMotion: 'reduce' })
  const shown = await page.locator('section svg.route-map:visible').evaluate((svg) => ({
    opacity: [...svg.querySelectorAll('.route-line, .route-dot')].map((shape) => getComputedStyle(shape).opacity),
    animations: svg.getAnimations({ subtree: true }).length,
  }))
  assert.deepEqual(shown, { opacity: Array(8).fill('1'), animations: 0 })
  await page.close()
})

// 發射的順序
const BERLIN = 2

// 讓正在播的航線立刻播完，之後再出現的動畫就一定是互動觸發的。
// 只處理亮橘線與城市點：一直循環的動畫（例如巡航的飛機）沒有終點，呼叫 finish() 會丟錯誤
const finishFlights = (page) =>
  page.locator('section svg.route-map:visible').evaluate((svg) =>
    svg
      .getAnimations({ subtree: true })
      .filter((animation) => animation.effect.target.matches('.route-line, .route-dot'))
      .forEach((animation) => animation.finish()),
  )

// 等到有航線在飛，回傳是哪幾條（0 是巴黎）、各自等幾秒才出發；等了 5 秒都沒有就回傳空的清單
const flightsAfterMove = async (page) => {
  const found = await page.waitForFunction(() => {
    const svg = [...document.querySelectorAll('section svg.route-map')].find((each) => each.checkVisibility())
    const flights = [...svg.querySelectorAll('.route-line')].flatMap((line, route) =>
      line.getAnimations().length > 0 ? [{ route, delay: getComputedStyle(line).animationDelay.split(', ')[0] }] : [],
    )
    return flights.length > 0 && flights
  }, undefined, { timeout: 5000 }).catch((error) => {
    if (error.name !== 'TimeoutError') throw error
  })
  return found ? found.jsonValue() : []
}

// 畫面上的座標：城市點的中心、城市名稱的中心、航線的正中間
const centerOf = async (locator) => {
  const box = await locator.boundingBox()
  return [box.x + box.width / 2, box.y + box.height / 2]
}
const dotOf = (page, route) => centerOf(page.locator('section svg.route-map:visible .route-dot').nth(route))
const labelOf = (page, name) => centerOf(page.locator('section svg.route-map:visible text', { hasText: name }))
const middleOf = (page, route) =>
  page.locator('section svg.route-map:visible .route-line').nth(route).evaluate((line) => {
    const { x, y } = line.getPointAtLength(line.getTotalLength() / 2).matrixTransform(line.getScreenCTM())
    return [x, y]
  })

test('滑到城市點、城市名稱或航線，只有那一條重飛', async () => {
  const page = await openHome()
  for (const [what, [x, y]] of [['城市點', await dotOf(page, BERLIN)], ['名稱', await labelOf(page, 'BERLIN')], ['航線', await middleOf(page, BERLIN)]]) {
    await page.mouse.move(0, 899) // 先移到圖外面
    await finishFlights(page)
    await page.mouse.move(x, y)
    assert.deepEqual(await flightsAfterMove(page), [{ route: BERLIN, delay: '0s' }], `滑到柏林的${what}`)
  }
  await page.close()
})

// 「沒有重播」不能靠等一段時間來確認。做法是接著滑到另一條線：要是剛才有重播，這時在飛的就會多出柏林
test('從城市點移到同一條線上，不重播', async () => {
  const page = await openHome()
  await finishFlights(page)
  await page.mouse.move(...(await dotOf(page, BERLIN)))
  await flightsAfterMove(page)
  await finishFlights(page)
  await page.mouse.move(...(await middleOf(page, BERLIN)))
  await page.mouse.move(...(await labelOf(page, 'STOCKHOLM')))
  const flights = await flightsAfterMove(page)
  assert.deepEqual(flights.map((flight) => flight.route), [3])
  await page.close()
})

test('滑到台北的點或名稱，四條同時重飛', async () => {
  const page = await openHome()
  const home = page.locator('section svg.route-map:visible circle[stroke-width="1.5"]') // 台北外圍的圓圈
  for (const [what, [x, y]] of [['點', await centerOf(home)], ['名稱', await labelOf(page, 'TAIPEI')]]) {
    await page.mouse.move(0, 899)
    await finishFlights(page)
    await page.mouse.move(x, y)
    assert.deepEqual(await flightsAfterMove(page), [0, 1, 2, 3].map((route) => ({ route, delay: '0s' })), `滑到台北的${what}`)
  }
  await page.close()
})

test('手機寬度：手指點城市，那一條重飛；搜尋框仍然點得到', async () => {
  const page = await openHome({ viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true })
  await finishFlights(page)
  await page.touchscreen.tap(...(await dotOf(page, BERLIN)))
  assert.deepEqual(await flightsAfterMove(page), [{ route: BERLIN, delay: '0s' }])
  // tap() 會先確認點下去的位置真的是搜尋框，被別的東西蓋住就會失敗
  const search = page.getByRole('searchbox', { name: '搜尋獎學金' })
  await search.tap({ timeout: 5000 })
  assert.ok(await search.evaluate((input) => input === document.activeElement), '點了搜尋框，游標應該在裡面')
  await page.close()
})

// 把動畫停在「打開首頁後第幾秒」，回傳飛機那一層的不透明度，以及每架飛機的中心離自己的航線（虛線）有多遠（畫面上的 px）。
// 和 opacityAt 一樣：先重新顯示讓動畫從頭開始，再暫停並指定時間，所以不必真的等
const planesAt = (page, seconds) =>
  page.locator('section svg.route-map:visible').evaluate((svg, time) => {
    svg.style.display = 'none'
    svg.getBoundingClientRect()
    svg.style.display = ''
    for (const animation of svg.getAnimations({ subtree: true })) {
      animation.pause()
      animation.currentTime = time * 1000
    }
    const tracks = [...svg.querySelectorAll('g[stroke-dasharray] path')]
    const planes = [...svg.querySelectorAll('.route-plane')].map((plane, route) => {
      const box = plane.getBoundingClientRect()
      const [x, y] = [box.left + box.width / 2, box.top + box.height / 2]
      // 沿著航線取 400 個點，找最近的那一個
      const track = tracks[route]
      const length = track.getTotalLength()
      let distance = Infinity
      for (let step = 0; step <= 400; step++) {
        const point = track.getPointAtLength((length * step) / 400).matrixTransform(track.getScreenCTM())
        distance = Math.min(distance, Math.hypot(point.x - x, point.y - y))
      }
      return { x, y, distance }
    })
    const layer = svg.querySelector('.route-planes')
    return { shown: layer ? Number(getComputedStyle(layer).opacity) : null, planes }
  }, seconds)

test('四架飛機各在自己的航線上，2.4 秒後出現，之後位置會變（寬螢幕與手機）', async () => {
  for (const viewport of [{ width: 1440, height: 900 }, { width: 375, height: 812 }]) {
    const page = await openHome({ viewport })
    const before = await planesAt(page, 2.3)
    assert.equal(before.shown, 0, `${viewport.width}px：2.3 秒時飛機還沒出現`)
    const shown = await planesAt(page, 3.5)
    assert.equal(shown.shown, 1, `${viewport.width}px：3.5 秒時飛機已經淡入`)
    assert.equal(shown.planes.length, 4, `${viewport.width}px：四架飛機`)
    const later = await planesAt(page, 6)
    for (const [route, plane] of [...shown.planes, ...later.planes].entries()) {
      assert.ok(plane.distance < 4, `${viewport.width}px：第 ${route % 4} 架離航線 ${plane.distance.toFixed(1)}px`)
    }
    for (const [route, plane] of later.planes.entries()) {
      const moved = Math.hypot(plane.x - shown.planes[route].x, plane.y - shown.planes[route].y)
      assert.ok(moved > 5, `${viewport.width}px：第 ${route} 架 2.5 秒只移動了 ${moved.toFixed(1)}px`)
    }
    await page.close()
  }
})

// 讀的是動畫設定，不是量時間
test('每架飛機一趟的時間與起點錯開：巴黎 20 秒、阿姆斯特丹 23 秒、柏林 26 秒、斯德哥爾摩 18 秒', async () => {
  const page = await openHome()
  const planes = await page.locator('section svg.route-map:visible .route-plane').evaluateAll((planes) =>
    planes.map((plane) => {
      const style = getComputedStyle(plane)
      return [style.animationDuration, style.animationDelay, style.animationIterationCount]
    }),
  )
  assert.deepEqual(planes, [['20s', '-6s', 'infinite'], ['23s', '-16s', 'infinite'], ['26s', '-12s', 'infinite'], ['18s', '-3s', 'infinite']])
  await page.close()
})

// 每架飛機的動畫是在播（running）還是停住（paused）
const planeStates = (page) =>
  page.locator('section svg.route-map:visible .route-plane').evaluateAll((planes) => planes.flatMap((plane) => plane.getAnimations().map((animation) => animation.playState)))

test('按暫停鈕飛機停住、按鈕變「繼續飛機動畫」，再按一次恢復；用鍵盤也按得到', async () => {
  const page = await openHome()
  await page.getByRole('button', { name: '暫停飛機動畫' }).click({ timeout: 5000 })
  assert.deepEqual(await planeStates(page), Array(4).fill('paused'))
  await page.getByRole('button', { name: '繼續飛機動畫' }).click({ timeout: 5000 })
  assert.deepEqual(await planeStates(page), Array(4).fill('running'))
  // 鍵盤：一直按 Tab，直到焦點落在暫停鈕上（最多 30 次），再按空白鍵
  for (let press = 0; press < 30; press++) {
    await page.keyboard.press('Tab')
    if (await page.evaluate(() => document.activeElement?.getAttribute('aria-label') === '暫停飛機動畫')) break
  }
  await page.keyboard.press('Space')
  assert.deepEqual(await planeStates(page), Array(4).fill('paused'), '用鍵盤按了暫停')
  assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')), '繼續飛機動畫')
  await page.close()
})

test('暫停飛機後，滑到城市亮橘線仍會重飛', async () => {
  const page = await openHome()
  await page.getByRole('button', { name: '暫停飛機動畫' }).click({ timeout: 5000 })
  await page.mouse.move(0, 899)
  await finishFlights(page)
  await page.mouse.move(...(await dotOf(page, BERLIN)))
  assert.deepEqual(await flightsAfterMove(page), [{ route: BERLIN, delay: '0s' }])
  // 被暫停的動畫也算「有動畫」，所以還要確認柏林的亮橘線真的在播
  const states = await page.locator('section svg.route-map:visible .route-line').nth(BERLIN).evaluate((line) => line.getAnimations().map((animation) => animation.playState))
  assert.ok(states.length > 0 && states.every((state) => state === 'running'), `柏林亮橘線的動畫狀態：${states}`)
  await page.close()
})

test('減少動態效果時，飛機看得到但不動，停在各自航線的 32%、66%、48%、20%；沒有暫停鈕', async () => {
  const page = await openHome({ reducedMotion: 'reduce' })
  const planes = await page.locator('section svg.route-map:visible .route-plane').evaluateAll((planes) =>
    planes.map((plane) => ({
      at: getComputedStyle(plane).offsetDistance,
      opacity: getComputedStyle(plane).opacity,
      layer: getComputedStyle(plane.parentElement).opacity,
      animations: plane.getAnimations().length,
    })),
  )
  assert.deepEqual(planes, ['32%', '66%', '48%', '20%'].map((at) => ({ at, opacity: '1', layer: '1', animations: 0 })))
  assert.equal(await page.getByRole('button', { name: /飛機動畫/ }).count(), 0, '沒有東西可停，所以不顯示暫停鈕')
  await page.close()
})

test('暫停鈕在 375、768、1440 寬都不和搜尋框、標題、導覽列、城市名稱重疊，也沒有水平捲軸', async () => {
  for (const width of [375, 768, 1440]) {
    const page = await openHome({ viewport: { width, height: 900 } })
    const found = await page.evaluate(() => {
      const box = (element) => element.getBoundingClientRect()
      const button = box(document.querySelector('button[aria-label="暫停飛機動畫"]'))
      const others = [
        ['搜尋框', document.querySelector('section form')],
        ['標題', document.querySelector('section h1')],
        ['導覽列', document.querySelector('nav[aria-label="主要導覽"]')],
        ...[...[...document.querySelectorAll('section svg.route-map')].find((svg) => svg.checkVisibility()).querySelectorAll('text')].map((label) => [label.textContent, label]),
      ]
      const overlaps = others
        .filter(([, element]) => {
          const other = box(element)
          return button.left < other.right && other.left < button.right && button.top < other.bottom && other.top < button.bottom
        })
        .map(([name]) => name)
      return { size: [button.width, button.height], overlaps, scrolls: document.documentElement.scrollWidth > document.documentElement.clientWidth }
    })
    assert.deepEqual(found, { size: [44, 44], overlaps: [], scrolls: false }, `寬度 ${width}px`)
    await page.close()
  }
})

test('首頁只有一個 h1、大標上方有航線標示、大標下方沒有說明句、有搜尋框', async () => {
  const page = await openHome()
  const hero = await page.evaluate(() => {
    const section = document.querySelector('section')
    const headings = section.querySelectorAll('h1')
    const h1 = headings[0]
    const eyebrow = h1?.previousElementSibling
    const form = section.querySelector('form')
    const between = []
    let node = h1?.nextElementSibling
    while (node && node !== form && !node.contains(form)) {
      between.push(node.tagName)
      node = node.nextElementSibling
    }
    return {
      text: section.innerText,
      h1Count: headings.length,
      h1Text: h1?.textContent?.trim() ?? '',
      eyebrowTag: eyebrow?.tagName ?? '',
      eyebrowText: eyebrow?.textContent?.trim() ?? '',
      betweenTags: between,
      hasForm: !!form,
    }
  })
  assert.equal(hero.h1Count, 1)
  assert.ok(hero.h1Text.length > 0)
  assert.equal(hero.eyebrowTag, 'P')
  assert.ok(hero.eyebrowText.length > 0)
  assert.ok(!hero.betweenTags.includes('P'), '大標下方不該有說明句')
  assert.ok(hero.hasForm)
  assert.ok(!hero.text.includes('整理歐洲的留學獎學金'), '大圖裡還有說明句')
  await page.close()
})

test('首頁外觀基準：搜尋按鈕、大圖底色、大標字體符合設計系統', async () => {
  for (const scheme of ['light', 'dark']) {
    const page = await openHome({ colorScheme: scheme, viewport: { width: 1280, height: 900 } })
    const result = await page.evaluate(() => {
      const readColor = (value) => {
        const probe = document.body.appendChild(document.createElement('span'))
        probe.style.backgroundColor = value
        const color = getComputedStyle(probe).backgroundColor
        probe.remove()
        return color
      }
      const button = document.querySelector('section form button[type="submit"]')
      const buttonStyle = getComputedStyle(button)
      const buttonBox = button.getBoundingClientRect()
      const hero = document.querySelector('section')
      const heroStyle = getComputedStyle(hero)
      const h1Style = getComputedStyle(document.querySelector('section h1'))
      return {
        button: {
          bgMatchesCta: buttonStyle.backgroundColor === readColor('var(--cta)'),
          colorIsWhite: buttonStyle.color === readColor('#ffffff'),
          weight: Number(buttonStyle.fontWeight),
          height: buttonBox.height,
          radius: parseFloat(buttonStyle.borderTopLeftRadius),
        },
        hero: {
          bgMatchesPrimary: heroStyle.backgroundColor === readColor('var(--primary)'),
          colorMatchesFg: heroStyle.color === readColor('var(--primary-foreground)'),
        },
        h1: {
          fontFamily: h1Style.fontFamily,
          fontWeight: h1Style.fontWeight,
          lineHeightRatio: parseFloat(h1Style.lineHeight) / parseFloat(h1Style.fontSize),
        },
      }
    })
    await page.close()
    assert.ok(result.button.bgMatchesCta, `${scheme}：搜尋按鈕底色不是 --cta`)
    assert.ok(result.button.colorIsWhite, `${scheme}：搜尋按鈕文字不是白色`)
    assert.ok(result.button.weight >= 700, `${scheme}：搜尋按鈕字重只有 ${result.button.weight}`)
    assert.ok(result.button.height >= 44, `${scheme}：搜尋按鈕高度只有 ${result.button.height}px`)
    assert.ok(result.button.radius >= result.button.height / 2, `${scheme}：搜尋按鈕圓角 ${result.button.radius}px 不到高度一半`)
    assert.ok(result.hero.bgMatchesPrimary, `${scheme}：大圖底色不是 --primary`)
    assert.ok(result.hero.colorMatchesFg, `${scheme}：大圖字色不是 --primary-foreground`)
    assert.match(result.h1.fontFamily, /^"?Noto Serif TC"?, .*serif$/, `${scheme}：大標字體不符：${result.h1.fontFamily}`)
    assert.equal(result.h1.fontWeight, '900', `${scheme}：大標字重不是 900`)
    assert.ok(Math.abs(result.h1.lineHeightRatio - 1.15) < 0.03, `${scheme}：大標行高比 ${result.h1.lineHeightRatio.toFixed(3)} 偏離 1.15`)
  }
})

test('360 寬時導覽列的站名、副標、連結不重疊，導覽列仍是 64px 高', async () => {
  for (const path of ['', 'about']) {
    const page = await openHome({ viewport: { width: 360, height: 812 } })
    if (path) await page.goto(`${app.url}${path}`, { waitUntil: 'networkidle' })
    const result = await page.evaluate(() => {
      const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
      const nav = document.querySelector('header nav')
      const navBox = nav.getBoundingClientRect()
      const brand = nav.querySelector('a')
      const brandBox = brand.getBoundingClientRect()
      const parts = [...brand.children]
      const nameEl = parts[0]
      const subEl = parts[1]
      const subStyle = subEl ? getComputedStyle(subEl) : null
      const links = [...nav.querySelectorAll('a')].slice(1)
      const items = [
        ...(nameEl ? [['站名', nameEl.getBoundingClientRect()]] : []),
        ...(subEl ? [['副標', subEl.getBoundingClientRect()]] : []),
        ...links.map((link) => [link.textContent.trim(), link.getBoundingClientRect()]),
      ]
      const clashes = []
      for (let i = 0; i < items.length; i++) {
        for (let j = i + 1; j < items.length; j++) {
          if (overlaps(items[i][1], items[j][1])) clashes.push(`${items[i][0]} × ${items[j][0]}`)
        }
      }
      return {
        navHeight: navBox.height,
        brandHeight: brandBox.height,
        partCount: parts.length,
        nameText: nameEl?.textContent.trim() ?? '',
        subText: subEl?.textContent.trim() ?? '',
        subFontSize: subStyle?.fontSize ?? '',
        subFontFamily: subStyle?.fontFamily ?? '',
        stacked: nameEl && subEl ? nameEl.getBoundingClientRect().bottom <= subEl.getBoundingClientRect().top + 1 : false,
        clashes,
      }
    })
    await page.close()
    const label = `/${path}`
    assert.equal(result.navHeight, 64, `${label}：導覽列高度是 ${result.navHeight}px`)
    assert.ok(result.brandHeight >= 44, `${label}：品牌連結高度只有 ${result.brandHeight}px`)
    assert.equal(result.partCount, 2, `${label}：品牌連結應該有站名與副標兩個子元素`)
    assert.ok(result.nameText.length > 0, `${label}：缺少站名`)
    assert.equal(result.subText, 'FIND SCHOLARSHIP', `${label}：副標文字不符`)
    assert.equal(result.subFontSize, '12px', `${label}：副標字級是 ${result.subFontSize}`)
    assert.match(result.subFontFamily, /IBM Plex Mono/, `${label}：副標字體不是等寬字：${result.subFontFamily}`)
    assert.ok(result.stacked, `${label}：站名應該在副標上方`)
    assert.deepEqual(result.clashes, [], `${label}：導覽列元素重疊`)
  }
})

test('375、1280、1440 寬，大標是兩行，在逗號後換行', async () => {
  for (const width of [375, 1280, 1440]) {
    const page = await openHome({ viewport: { width, height: 900 } })
    const result = await page.evaluate(() => {
      const h1 = document.querySelector('section h1')
      const textNodes = [...h1.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE && node.textContent.trim().length > 0)
      const linesOf = (node) => {
        const range = document.createRange()
        range.selectNodeContents(node)
        return [...range.getClientRects()].map((rect) => Math.round(rect.top))
      }
      const perNode = textNodes.map((node) => ({ text: node.textContent.trim(), tops: [...new Set(linesOf(node))] }))
      const allTops = [...new Set(perNode.flatMap((entry) => entry.tops))]
      return {
        fontSize: parseFloat(getComputedStyle(h1).fontSize),
        perNode,
        lineCount: allTops.length,
      }
    })
    await page.close()
    assert.equal(result.perNode.length, 2, `${width}px：大標應由兩段文字組成（中間換行），實際：${JSON.stringify(result.perNode)}`)
    assert.ok(result.perNode[0].text.endsWith('，'), `${width}px：第一行應在逗號後換行，實際：${result.perNode[0].text}`)
    assert.equal(result.perNode[0].tops.length, 1, `${width}px：第一段不該再自動折行`)
    assert.equal(result.perNode[1].tops.length, 1, `${width}px：第二段不該再自動折行`)
    assert.ok(result.perNode[1].tops[0] > result.perNode[0].tops[0], `${width}px：第二行應在第一行下方`)
    assert.equal(result.lineCount, 2, `${width}px：大標應該是兩行，實際 ${result.lineCount} 行`)
    if (width >= 1280) {
      assert.equal(result.fontSize, 84, `${width}px：大標字級上限應為 84px，實際 ${result.fontSize}px`)
    }
  }
})

test('360、375、430、768、1024、1280、1440 寬，大標和它上方的小字不蓋住任何城市名與城市點', async () => {
  for (const width of [360, 375, 430, 768, 1024, 1280, 1440]) {
    const page = await openHome({ viewport: { width, height: 900 } })
    const overlaps = await page.evaluate(() => {
      const hits = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
      const h1 = document.querySelector('section h1')
      const eyebrow = h1.previousElementSibling
      const svg = [...document.querySelectorAll('section svg.route-map')].find((el) => el.checkVisibility())
      const targets = [
        ...[...svg.querySelectorAll('text')].map((el) => [`城市名 ${el.textContent}`, el.getBoundingClientRect()]),
        ...[...svg.querySelectorAll('circle:not([data-route])')].map((el, idx) => [`城市點 #${idx + 1}`, el.getBoundingClientRect()]),
      ]
      const sources = [
        ['大標', h1.getBoundingClientRect()],
        ['上方小字', eyebrow.getBoundingClientRect()],
      ]
      const found = []
      for (const [srcName, srcBox] of sources) {
        for (const [dstName, dstBox] of targets) {
          if (hits(srcBox, dstBox)) found.push(`${srcName} 蓋到 ${dstName}`)
        }
      }
      return found
    })
    await page.close()
    assert.deepEqual(overlaps, [], `${width}px：${overlaps.join('、')}`)
  }
})

test('搜尋框下的小字在 360 寬是一行、對比至少 4.5，各寬度都不碰到暫停鈕', async () => {
  const expectedText = '收錄全額津貼與部分減免・標註截止期限與申請門檻'
  for (const width of [360, 375, 430, 768, 1024, 1280, 1440]) {
    const page = await openHome({ viewport: { width, height: 900 } })
    const result = await page.evaluate(() => {
      const note = document.querySelector('section form + p')
      if (!note) return { exists: false }
      const section = document.querySelector('section')
      const noteBox = note.getBoundingClientRect()
      const pause = document.querySelector('button[aria-label="暫停飛機動畫"]')
      const pauseBox = pause.getBoundingClientRect()
      const overlapsPause = noteBox.left < pauseBox.right && pauseBox.left < noteBox.right && noteBox.top < pauseBox.bottom && pauseBox.top < noteBox.bottom

      const range = document.createRange()
      range.selectNodeContents(note)
      const lineCount = new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size

      // Canvas 2D 先填滿背景色再疊填文字色，算出實際渲染的混合 RGB 與 WCAG 對比度
      const canvas = document.createElement('canvas')
      canvas.width = 1
      canvas.height = 1
      const ctx = canvas.getContext('2d', { willReadFrequently: true })
      const bgColor = getComputedStyle(section).backgroundColor
      const fgColor = getComputedStyle(note).color
      ctx.fillStyle = bgColor
      ctx.fillRect(0, 0, 1, 1)
      const bgRgb = [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3)
      ctx.fillStyle = fgColor
      ctx.fillRect(0, 0, 1, 1)
      const fgRgb = [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3)
      const luminance = (rgb) => {
        const [r, g, b] = rgb.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
      }
      const [hi, lo] = [luminance(fgRgb), luminance(bgRgb)].sort((a, b) => b - a)
      return {
        exists: true,
        text: note.textContent.trim(),
        fontSize: getComputedStyle(note).fontSize,
        lineCount,
        ratio: (hi + 0.05) / (lo + 0.05),
        overlapsPause,
      }
    })
    await page.close()
    assert.ok(result.exists, `${width}px：找不到搜尋框下的小字 <p>`)
    assert.equal(result.text, expectedText, `${width}px：小字內容不符：${result.text}`)
    assert.ok(!result.overlapsPause, `${width}px：搜尋框下的小字碰到暫停鈕`)
    if (width === 360) {
      assert.equal(result.lineCount, 1, `360px：小字應該是一行，實際 ${result.lineCount} 行`)
      assert.equal(result.fontSize, '12px', `360px：小字字級應該是 12px，實際 ${result.fontSize}`)
      assert.ok(result.ratio >= 4.5, `360px：小字對比度只有 ${result.ratio.toFixed(2)}（要 ≥ 4.5）`)
    }
    if (width === 1280) {
      assert.equal(result.fontSize, '14px', `1280px：小字字級應該是 14px，實際 ${result.fontSize}`)
    }
  }
})

test('360 寬時搜尋提示字完整顯示；輸入的字仍是 16px；有輸入時清除鈕能用', async () => {
  const phone = await openHome({ viewport: { width: 360, height: 812 } })
  try {
    const phoneInfo = await phone.evaluate(async () => {
      await document.fonts.ready
      const input = document.querySelector('section input[type="search"]')
      const inputStyle = getComputedStyle(input)
      const phStyle = getComputedStyle(input, '::placeholder')
      // 用隱藏 span 照 ::placeholder 的字體與字距實際排版，避免 canvas 與瀏覽器文字寬度有誤差
      const span = document.createElement('span')
      span.textContent = input.placeholder
      span.style.cssText = `position:fixed;visibility:hidden;white-space:nowrap;font:${phStyle.font};letter-spacing:${phStyle.letterSpacing}`
      document.body.appendChild(span)
      const measuredWidth = span.getBoundingClientRect().width
      span.remove()
      return {
        placeholder: input.placeholder,
        inputFontSize: inputStyle.fontSize,
        phFontSize: phStyle.fontSize,
        measuredWidth,
        // ::placeholder 的實際排版寬度會扣掉 ::-webkit-search-cancel-button 預留空間，比 clientWidth 準
        placeholderBoxWidth: parseFloat(phStyle.width),
      }
    })
    assert.ok(phoneInfo.placeholder.length > 0, '360px：搜尋框應有提示字')
    assert.equal(phoneInfo.inputFontSize, '16px', `輸入字級應該是 16px，實際 ${phoneInfo.inputFontSize}`)
    assert.equal(phoneInfo.phFontSize, '14px', `手機提示字級應該是 14px，實際 ${phoneInfo.phFontSize}`)
    assert.ok(
      Number.isFinite(phoneInfo.placeholderBoxWidth) && phoneInfo.placeholderBoxWidth > 0,
      `360px：讀不到 ::placeholder 寬度，實際 ${phoneInfo.placeholderBoxWidth}`,
    )
    assert.ok(
      phoneInfo.measuredWidth <= phoneInfo.placeholderBoxWidth,
      `360px：提示字寬 ${phoneInfo.measuredWidth.toFixed(1)}px 超過提示字可用寬度 ${phoneInfo.placeholderBoxWidth}px`,
    )

    // 有輸入內容時，type="search" 的原生清除鈕要照常顯示並可清空
    const searchInput = phone.locator('section input[type="search"]')
    await searchInput.fill('德國')
    const inputBox = await searchInput.boundingBox()
    await phone.mouse.click(inputBox.x + inputBox.width - 8, inputBox.y + inputBox.height / 2)
    assert.equal(await searchInput.inputValue(), '', '360px：有輸入內容時按原生清除鈕應該清空搜尋框')
  } finally {
    await phone.close()
  }

  const desktop = await openHome({ viewport: { width: 1280, height: 900 } })
  const desktopInfo = await desktop.evaluate(() => {
    const input = document.querySelector('section input[type="search"]')
    return { placeholder: input.placeholder, inputFontSize: getComputedStyle(input).fontSize }
  })
  await desktop.close()
  assert.ok(desktopInfo.placeholder.length > 0, '1280px：搜尋框應有提示字')
  assert.equal(desktopInfo.inputFontSize, '16px')
})

test('360、375、430、768、1280、1440 寬，淺色與深色，首頁都沒有水平捲軸', async () => {
  for (const scheme of ['light', 'dark']) {
    for (const width of [360, 375, 430, 768, 1280, 1440]) {
      const page = await openHome({ colorScheme: scheme, viewport: { width, height: 900 } })
      const { scrollWidth, clientWidth } = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }))
      await page.close()
      assert.ok(scrollWidth <= clientWidth, `${scheme} ${width}px：出現水平捲軸（${scrollWidth} > ${clientWidth}）`)
    }
  }
})




