// 詳細頁的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

const evidence = 'Applications must be submitted through the online portal at https://www.example.org/a/very/long/path/without/any/break/application-form-2027'
const cycle = {
  description: '2026-10-01 → 2027-01-08（開放中，截止日要再看官網確認）Grant application period', intake: null, label: null, opens_at: null,
  closes_at: '2027-01-08T15:59:00Z', timezone: null, timezone_assumed: true, status: 'open', estimated: false, nationality_scope: 'all',
  nationalities: [], funding: 'any', evidence, verification: 'supported',
}
// 故意放很長的名稱與網址，確認不會把版面撐寬
const DETAIL = {
  id: 7, has_unseen_changes: false, name: 'Sample International Postgraduate Research Excellence Scholarship Programme', provider: '範例機構',
  countries: [{ code: 'FR', name: '法國' }], degrees: ['master', 'phd'], fields: [], coverage: '範例補助內容', amount: null,
  amounts: [{ value: 1200, percent: null, currency: 'EUR', period: 'month', kind: 'living_allowance', applies_to: null, evidence, status: 'supported' }],
  deadline_line: '2026-10-01 → 2027-01-08（開放中）', amount_headline: '每月 €1,200 起', language_requirements: null, other_eligibility: null,
  how_to_apply: 'after_offer', how_to_apply_evidence: null, how_to_apply_check: null, no_date_text: null, nationality_groups: [], nationality_scope: 'all',
  nationalities: [], nationality_conditions: null, nationality_evidence: null, nationality_check: null, degrees_evidence: null, degrees_check: null,
  official_url: 'https://www.example.org/a/very/long/path/without/any/break/application-form-2027', status: 'active', stale: false,
  last_verified_at: '2026-12-14T02:00:00Z', categories: [], cycles: [cycle, { ...cycle, status: 'closed' }], summary: [], offered: 'yes', offered_evidence: null,
  next_cycle_note: null, next_cycle_evidence: null, other_dates: [], requirements: [{ doc_type: 'cv', details: null, required: true, count: null, category: null, evidence }],
  scores: [], changes: [], tie: null, tie_owner: null, siblings: [],
}

let browser, app
before(async () => {
  app = await serveBuiltApp({ '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' }, '/api/scholarships/7': DETAIL })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

test('詳細頁在四種寬度都沒有水平捲軸', async () => {
  assert.deepEqual(await checkLayout(browser, `${app.url}scholarships/7`), [])
})

test('手機寬度：可以按的東西至少 44px 高；按跳轉鈕會捲到那一區', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${app.url}scholarships/7`, { waitUntil: 'networkidle' })
  const small = await page.locator('main nav a, main summary, main section[aria-label="重點"] a, main a:has-text("回列表")').evaluateAll((all) =>
    all.filter((item) => item.getBoundingClientRect().height < 44).map((item) => item.textContent),
  )
  assert.deepEqual(small, [])
  await page.getByRole('navigation', { name: '本頁內容' }).getByRole('link', { name: '文件' }).click()
  // 網頁先換網址、重畫，畫完才捲動；電腦忙時按完立刻量會量到捲動前的位置，所以最多等 2 秒
  await page
    .waitForFunction(() => {
      const top = document.getElementById('docs').getBoundingClientRect().top
      return top >= 0 && top < 812
    }, null, { timeout: 2000 })
    .catch(async (error) => {
      const top = await page.locator('#docs').evaluate((section) => section.getBoundingClientRect().top)
      assert.fail(`「要交的文件」那一區 2 秒內沒有進到畫面裡（上邊在 ${top}px）：${error.message}`)
    })
  await page.close()
})

test('手機 360px 寬：淺色與深色都不左右捲動，回報連結至少 44×44px', async () => {
  for (const colorScheme of ['light', 'dark']) {
    const page = await browser.newPage({ viewport: { width: 360, height: 812 }, colorScheme })
    await page.goto(`${app.url}scholarships/7`, { waitUntil: 'networkidle' })
    const { content, visible } = await page.evaluate(() => ({
      content: document.documentElement.scrollWidth,
      visible: document.documentElement.clientWidth,
    }))
    assert.ok(content <= visible, `${colorScheme} 360px 出現水平捲軸：${content} > ${visible}`)
    const box = await page.locator('#source').getByRole('link', { name: '資料有錯？告訴我們' }).boundingBox()
    assert.ok(box && box.height >= 44 && box.width >= 44, `${colorScheme} 回報連結尺寸不足 44×44px：${JSON.stringify(box)}`)
    await page.close()
  }
})
