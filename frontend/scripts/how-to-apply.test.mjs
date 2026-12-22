// 「AI 讀不出確定的申請方式」只給工作台看（issue #120）：訪客那一列不顯示。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const UNSURE = 'AI 讀不出確定的申請方式'
const DETAIL = {
  id: 9, has_unseen_changes: false, name: 'Sample Unclear Apply Scholarship', name_zh: null, provider: null,
  countries: [{ code: 'FR', name: '法國' }], degrees: ['master'], fields: [], coverage: null, amount: null, amounts: [],
  deadline_line: null, amount_headline: null, language_requirements: null, other_eligibility: null,
  how_to_apply: 'unclear', how_to_apply_evidence: 'Apply through the portal.', how_to_apply_check: 'not_supported',
  no_date_text: '官網沒寫截止日', nationality_groups: [], nationality_scope: 'all', nationalities: [], nationality_conditions: null,
  nationality_evidence: null, nationality_check: null, degrees_evidence: null, degrees_check: null, official_url: null,
  status: 'active', stale: false, last_verified_at: null, categories: [], cycles: [], summary: [], offered: 'unclear',
  offered_evidence: null, next_cycle_note: null, next_cycle_evidence: null, other_dates: [], requirements: [], scores: [],
  changes: [], tie: null, tie_owner: null, siblings: [],
}
const VISITOR = { authenticated: false, user: null, auth_mode: 'google' }
const OWNER = { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' }

let browser, visitorApp, ownerApp
before(async () => {
  visitorApp = await serveBuiltApp({ '/api/auth/me': VISITOR, '/api/scholarships/9': DETAIL })
  ownerApp = await serveBuiltApp({ '/api/auth/me': OWNER, '/api/scholarships/9': DETAIL })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  visitorApp?.close()
  ownerApp?.close()
})

// 打開詳細頁，等「資格」那一區畫出來，回傳整頁文字
async function pageText(app) {
  const page = await browser.newPage()
  await page.goto(`${app.url}scholarships/9`)
  await page.locator('#eligibility').getByText('可讀學位').waitFor()
  const text = await page.locator('main').innerText()
  await page.close()
  return text
}

test('訪客看不到「申請方式不確定」那一列', async () => {
  const text = await pageText(visitorApp)
  assert.ok(!text.includes(UNSURE), '訪客頁面不該有這句')
  assert.ok(!text.includes('怎麼申請'), '重點區不該有「怎麼申請」那一列')
})

test('工作台照舊看到「申請方式不確定」', async () => {
  assert.ok((await pageText(ownerApp)).includes(UNSURE))
})
