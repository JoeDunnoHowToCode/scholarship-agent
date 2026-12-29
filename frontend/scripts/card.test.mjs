// 獎學金卡片與詳細頁的畫面（docs/rebrand-plan.md 段 C）：對建置好的網頁用真的 Chrome 檢查；先跑 npm run build。
// 量「放不放得下」時一律看實際畫出來的結果，不用文字寬度推算。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

// 台灣時間的今天往後加幾天，格式 2026-12-20
const taipeiDay = (days) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Taipei' }).format(new Date(Date.now() + days * 86_400_000))

const row = (change) => ({
  id: 1, name: 'Sample Grant', short_name: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }], degrees: ['master', 'phd'],
  status: 'active', stale: false, next_deadline: `${taipeiDay(20)}T09:59:00Z`, deadline_line: `${taipeiDay(-30)} → ${taipeiDay(20)}（開放中）`,
  no_date_text: null, score: null, category: null, group: null, time_reason: null, unclear: [], failed: [], amount_headline: '每月 1,400 EUR',
  official_url: null, has_unseen_changes: false, tie: 'programme', tie_owner: 'Sample Programme', award_type: null, funding_level: 'full_living',
  listed_at: null, ...change,
})
// 真實資料最長的名稱有 155 個字；再加一個中間沒有空格的長字，確認不會撐寬
const LONG_NAME = `International Postgraduate Research Excellence Scholarship Programme for Outstanding Applicants in Engineering, Science, Medicine and the Humanities ${'Verylongword'.repeat(5)} (END)`
const ROWS = [
  row({ id: 1, name: 'Sample Grant' }),
  row({ id: 2, name: LONG_NAME, stale: true, award_type: 'after_enrolment', funding_level: 'living', amount_headline: null }),
]

// 詳細頁的資料：和列表第 2 筆同一筆（最長的名稱），另外有短名，所以頁首會同時有短名與完整原名
const DETAIL = {
  ...ROWS[1], short_name: 'Verylong Grant', fields: [], coverage: null, amount: null, amounts: [], language_requirements: null, other_eligibility: null,
  how_to_apply: 'separate', how_to_apply_evidence: null, how_to_apply_check: null, nationality_groups: [], nationality_scope: 'all', nationalities: [],
  nationality_conditions: null, nationality_evidence: null, nationality_check: null, degrees_evidence: null, degrees_check: null,
  official_url: 'https://www.example.org/apply', last_verified_at: null, categories: [], cycles: [], summary: [], offered: 'unclear', offered_evidence: null,
  next_cycle_note: null, next_cycle_evidence: null, other_dates: [], requirements: [], scores: [], changes: [], siblings: [],
}

let browser, app
before(async () => {
  app = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    '/api/scholarships': { rows: ROWS, scores_outdated: false, semantic: false, understood: null, alternatives: [] },
    '/api/scholarships/2': DETAIL,
  })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

async function openList(options = {}, path = 'scholarships') {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, ...options })
  // 有些電腦的 Chrome 有系統的分享選單，測試按了會打不開；拿掉它，固定測「改成複製」這條路
  await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }))
  page.setDefaultTimeout(5000) // 找不到東西時早點失敗，不要等預設的 30 秒
  page.setDefaultNavigationTimeout(30_000) // 開頁面用預設的 30 秒：很多測試同時開 Chrome 時，5 秒不夠
  await page.goto(`${app.url}${path}`, { waitUntil: 'networkidle' })
  await page.locator('main article').first().waitFor()
  return page
}

test('卡片外觀：卡片底色、細邊框、圓角、沒有陰影；票根虛線手機在上、桌機在左', async () => {
  for (const colorScheme of ['light', 'dark']) {
    for (const [width, side, otherSide] of [[375, 'Top', 'Left'], [1280, 'Left', 'Top']]) {
      const page = await openList({ viewport: { width, height: 900 }, colorScheme })
      const look = await page.locator('main article').first().evaluate((card, [side, otherSide]) => {
        // 把設計系統的顏色變數換成瀏覽器算出來的顏色，才能和元件的顏色比
        const color = (name) => {
          const probe = document.body.appendChild(document.createElement('i'))
          probe.style.color = `var(${name})`
          const value = getComputedStyle(probe).color
          probe.remove()
          return value
        }
        const cardStyle = getComputedStyle(card)
        const stub = getComputedStyle(card.lastElementChild)
        return {
          background: cardStyle.backgroundColor === color('--card'),
          border: [cardStyle.borderTopWidth, cardStyle.borderTopStyle, cardStyle.borderTopColor],
          radius: cardStyle.borderTopLeftRadius,
          shadow: cardStyle.boxShadow,
          dashed: [stub[`border${side}Width`], stub[`border${side}Style`], stub[`border${side}Color`] === color('--border')],
          otherSide: stub[`border${otherSide}Width`],
        }
      }, [side, otherSide])
      assert.deepEqual(look, {
        background: true,
        border: ['1px', 'solid', 'rgba(0, 0, 0, 0)'],
        radius: '18px', // 改版前實際畫出來的值（index.css 的 rounded-2xl），確認改版沒有動到
        shadow: 'none',
        dashed: ['2px', 'dashed', true],
        otherSide: '0px',
      }, `${colorScheme} ${width}px`)
      await page.close()
    }
  }
})

test('很長的名稱完整畫出來：沒有省略號、最後一個字看得到、不超出卡片', async () => {
  for (const width of [360, 1280]) {
    const page = await openList({ viewport: { width, height: 900 } })
    const problems = await page.locator('main article', { hasText: '(END)' }).evaluate((card) => {
      const title = card.querySelector('h3')
      const box = card.getBoundingClientRect()
      const found = []
      if (title.scrollHeight > title.clientHeight + 1) found.push(`標題內容高 ${title.scrollHeight}px，只畫出 ${title.clientHeight}px`)
      // 量每一行字實際的位置，不是量外框
      const range = document.createRange()
      range.selectNodeContents(title)
      for (const line of range.getClientRects()) {
        if (line.right > box.right || line.left < box.left) found.push(`有一行超出卡片：${line.left}～${line.right}`)
      }
      return found
    })
    assert.deepEqual(problems, [], `${width}px`)
    await page.close()
  }
})

// 量卡片裡每一段字實際畫在哪裡：超出卡片、或兩段字疊在一起，就列出來
const layoutProblems = (card) =>
  card.evaluate((element) => {
    const box = element.getBoundingClientRect()
    const inside = (rect) => rect.left >= box.left && rect.right <= box.right && rect.top >= box.top && rect.bottom <= box.bottom
    const pieces = []
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      const parent = walker.currentNode.parentElement
      if (parent.closest('.sr-only, button')) continue // 只給螢幕閱讀器的字看不見；按鈕的字由外框代表
      const range = document.createRange()
      range.selectNodeContents(walker.currentNode)
      for (const rect of range.getClientRects()) pieces.push({ text: walker.currentNode.textContent, node: walker.currentNode, rect })
    }
    const button = element.querySelector('button')
    if (button) pieces.push({ text: '分享鈕的外框', node: button, rect: button.getBoundingClientRect() })
    const found = pieces.filter(({ rect }) => !inside(rect)).map(({ text }) => `超出卡片：${text}`)
    pieces.forEach((a, index) => {
      for (const b of pieces.slice(index + 1)) {
        const wide = Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left)
        const high = Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top)
        if (a.node !== b.node && wide > 1 && high > 1) found.push(`疊在一起：${a.text}｜${b.text}`)
      }
    })
    return found
  })

test('路線、標題、補助、截止日、倒數、分享鈕都在同一張卡裡，提示出現時也不互相蓋住', async () => {
  for (const width of [360, 640, 1280]) {
    const page = await openList({ viewport: { width, height: 900 } })
    const card = page.locator('main article').first()
    const texts = await card.innerText()
    for (const part of ['台灣 → 法國', 'Sample Grant', '每月 1,400 EUR', taipeiDay(20), '剩 20 天']) assert.ok(texts.includes(part), `${width}px 卡片少了 ${part}`)
    for (const each of await page.locator('main article').all()) assert.deepEqual(await layoutProblems(each), [], `${width}px`)

    // 成功與失敗的提示都要放得下
    for (const works of [true, false]) {
      await page.evaluate((works) => {
        Object.defineProperty(navigator, 'clipboard', { configurable: true, value: works ? { writeText: async () => {} } : undefined })
        document.execCommand = () => false
      }, works)
      await card.getByRole('status').filter({ hasText: /^$/ }).waitFor({ state: 'attached' }) // 等上一個提示消失
      await card.getByRole('button').click()
      await card.getByRole('status').filter({ hasText: works ? '已複製' : '複製失敗' }).waitFor()
      assert.deepEqual(await layoutProblems(card), [], `${width}px 提示${works ? '成功' : '失敗'}`)
    }
    assert.equal(new URL(page.url()).pathname, '/scholarships') // 按複製沒有換頁
    await page.close()
  }
})

test('分享鈕至少 44×44px、有看得見的字與外框，用鍵盤 Tab 到就能按', async () => {
  const page = await openList({ viewport: { width: 375, height: 812 } })
  await page.evaluate(() => {
    window.copied = []
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text) => window.copied.push(text) } })
  })
  const button = page.locator('main article').first().getByRole('button', { name: /分享.*Sample Grant/ })
  assert.equal(await button.count(), 1, '卡片沒有分享鈕')
  const { width, height } = await button.boundingBox()
  assert.ok(width >= 44 && height >= 44, `分享鈕是 ${width}×${height}px`)
  assert.equal((await button.innerText()).trim(), '分享')
  assert.notEqual(await button.evaluate((item) => getComputedStyle(item).borderTopColor), 'rgba(0, 0, 0, 0)', '分享鈕沒有外框')
  // 從卡片的標題連結往後按一次 Tab，就是同一張卡的分享鈕
  await page.getByRole('link', { name: 'Sample Grant' }).focus()
  await page.keyboard.press('Tab')
  assert.ok(await button.evaluate((item) => item === document.activeElement), 'Tab 沒有停在分享鈕')
  await page.keyboard.press('Enter')
  await page.waitForFunction(() => window.copied.length > 0, null, { timeout: 3000 })
  assert.deepEqual(await page.evaluate(() => window.copied), [`${app.url}scholarships/1`])
  assert.equal(new URL(page.url()).pathname, '/scholarships')
  await page.close()
})

test('分享鈕在卡片右下角，「複製失敗」的提示出現時也留在右下角', async () => {
  // 按鈕右緣、下緣離卡片邊緣的距離；24px 內距加 1px 邊框＝25px
  const gaps = (card) =>
    card.evaluate((element) => {
      const box = element.getBoundingClientRect()
      const button = element.querySelector('button').getBoundingClientRect()
      return { right: Math.round(box.right - button.right), bottom: Math.round(box.bottom - button.bottom) }
    })
  for (const width of [360, 640, 1280]) {
    const page = await openList({ viewport: { width, height: 900 } })
    for (const card of await page.locator('main article').all()) assert.deepEqual(await gaps(card), { right: 25, bottom: 25 }, `${width}px`)
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
      document.execCommand = () => false
    })
    const card = page.locator('main article').first()
    await card.getByRole('button').click()
    await card.getByRole('status').filter({ hasText: '複製失敗' }).waitFor()
    assert.deepEqual(await gaps(card), { right: 25, bottom: 25 }, `${width}px 提示出現時`)
    await page.close()
  }
})

test('帶篩選的列表 → 詳細頁 → 回列表，網址與篩選都還在', async () => {
  const page = await openList({}, 'scholarships?open=0&degree=master')
  const listUrl = page.url()
  const master = page.getByRole('combobox', { name: '學位', exact: true }).filter({ hasText: '碩士' })
  assert.equal(await master.count(), 1, '進列表時學位選單沒有選著碩士')
  await page.locator('main article').nth(1).getByRole('link').click()
  await page.getByRole('heading', { level: 1, name: 'Verylong Grant' }).waitFor()
  await page.getByRole('link', { name: /回列表/ }).click()
  await page.locator('main article').first().waitFor()
  assert.equal(page.url(), listUrl)
  assert.equal(await master.count(), 1, '回列表後學位選單沒有選著碩士')
  await page.close()
})

test('六種寬度、淺色與深色，列表與詳細頁都沒有水平捲軸', async () => {
  const problems = []
  for (const colorScheme of ['light', 'dark']) {
    for (const path of ['scholarships', 'scholarships/2']) {
      const page = await browser.newPage({ colorScheme })
      await page.goto(`${app.url}${path}`, { waitUntil: 'networkidle' })
      await page.getByRole('button', { name: /^分享/ }).first().waitFor() // 內容出來了才量
      for (const width of [360, 375, 430, 768, 1280, 1440]) {
        await page.setViewportSize({ width, height: 900 })
        const { content, visible } = await page.evaluate(() => ({ content: document.documentElement.scrollWidth, visible: document.documentElement.clientWidth }))
        if (content > visible) problems.push(`${colorScheme} ${path} ${width}px：內容寬 ${content}px`)
      }
      await page.close()
    }
  }
  assert.deepEqual(problems, [])
})

test('詳細頁按下複製後，按鈕留在原位，不會被「已複製」推走', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }))
  await page.goto(`${app.url}scholarships/2`, { waitUntil: 'networkidle' })
  await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async () => {} } }))
  const button = page.getByRole('button', { name: /^分享/ })
  const before = (await button.boundingBox()).x
  await button.click()
  await page.getByRole('status').filter({ hasText: '已複製' }).waitFor()
  assert.equal((await button.boundingBox()).x, before)
  await page.close()
})

test('詳細頁的分享鈕不壓到下面的「台灣 → 國家」，也不貼著「回列表」', async () => {
  const page = await browser.newPage()
  await page.goto(`${app.url}scholarships/2`, { waitUntil: 'networkidle' })
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 900 })
    const button = await page.getByRole('button', { name: /^分享/ }).boundingBox()
    const back = await page.getByRole('link', { name: /回列表/ }).boundingBox()
    const header = await page.locator('main header').boundingBox()
    assert.ok(header.y - (button.y + button.height) >= 8, `${width}px 按鈕下緣離標題區只有 ${header.y - (button.y + button.height)}px`)
    assert.ok(button.x - (back.x + back.width) >= 8, `${width}px 按鈕離「回列表」只有 ${button.x - (back.x + back.width)}px`)
  }
  await page.close()
})
