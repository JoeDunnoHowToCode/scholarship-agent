// 「今天」頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

// 名稱故意很長，確認手機上會換行而不是把頁面撐寬
const row = (id) => ({
  id, name: `Sample Excellence Scholarship for International Students ${id}`, name_zh: null, provider: '範例機構', countries: [{ code: 'FR', name: '法國' }],
  degrees: ['master', 'phd'], status: 'active', stale: false, next_deadline: '2027-01-08T09:59:00Z', deadline_line: `2026-10-01 → 2027-01-0${id}（開放中）`,
  no_date_text: null, score: 80 + id, category: null, group: 'pass', time_reason: null, unclear: [], failed: [],
  amount_headline: null, official_url: null, has_unseen_changes: false,
})
const event = (id) => ({
  id, kind: 'change', title: `Sample Excellence Scholarship ${id}`, scholarship_id: id, lines: ['截止日 2027-01-07 → 2027-01-08'],
  url: null, status: 'sent', created_at: '2026-12-16T00:12:00Z', sent_at: '2026-12-16T00:12:00Z',
})
const FAKE_API = {
  '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' },
  '/api/scholarships': { rows: [1, 2, 3].map(row), scores_outdated: false, semantic: false },
  '/api/events': [1, 2, 3].map(event),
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

const open = async (width) => {
  const page = await browser.newPage({ viewport: { width, height: 800 } })
  await page.clock.setFixedTime('2026-12-16T04:00:00Z') // 固定今天是哪一天，「剩幾天」才不會過期
  await page.goto(`${app.url}today`, { waitUntil: 'networkidle' })
  return page
}

test('四種寬度都沒有水平捲軸', async () => {
  assert.deepEqual(await checkLayout(browser, `${app.url}today`), [])
})

test('桌機「有變更」在「快截止」右邊；手機三塊由上往下排', async () => {
  const boxOf = (page, name) => page.getByRole('region', { name }).boundingBox()
  const desktop = await open(1440)
  const [closing, changed] = [await boxOf(desktop, '快截止'), await boxOf(desktop, '有變更')]
  assert.equal(changed.y, closing.y)
  assert.ok(changed.x >= closing.x + closing.width)
  await desktop.close()

  const phone = await open(375)
  const tops = []
  for (const name of ['快截止', '最適合你', '有變更']) tops.push(await boxOf(phone, name))
  assert.ok(tops[0].y + tops[0].height <= tops[1].y && tops[1].y + tops[1].height <= tops[2].y)
  assert.equal(new Set(tops.map((box) => box.x)).size, 1)
  await phone.close()
})

test('手機上每個連結都至少 44px 高', async () => {
  const page = await open(375)
  for (const link of await page.locator('main a').all()) {
    const { height } = await link.boundingBox()
    assert.ok(height >= 44, `「${await link.innerText()}」只有 ${height}px`)
  }
  await page.close()
})
