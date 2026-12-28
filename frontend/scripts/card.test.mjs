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

let browser, app
before(async () => {
  app = await serveBuiltApp({
    '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
    '/api/scholarships': { rows: ROWS, scores_outdated: false, semantic: false, understood: null, alternatives: [] },
  })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

async function openList(options = {}, path = 'scholarships') {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, ...options })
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
