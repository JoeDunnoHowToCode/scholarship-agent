// 搜尋看得懂國家與學位、搜不到時給出路（#112），用真的 Chrome 開建置好的網頁。先跑 npm run build。
// 後端是假的：依網址參數回應，模擬後端認出「德國」「碩士」之後回傳的 understood 與 alternatives。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const row = { id: 1, name: 'Sample German Scholarship', provider: null, countries: [{ code: 'DE', name: '德國' }],
  degrees: ['master'], status: 'active', stale: false, next_deadline: null, deadline_line: null, no_date_text: null, score: null,
  category: null, group: null, time_reason: null, unclear: [], failed: [], amount_headline: null, official_url: null, has_unseen_changes: false }
const nothing = { country: null, degree: null, q: '', tags: [] }
const list = (rows, understood = null, alternatives = []) => ({ rows, scores_outdated: false, semantic: false, understood, alternatives })

// 模擬後端：搜尋字裡的「德國」「碩士」變成篩選，剩下的字才當關鍵字；zzz 這種字什麼都找不到
function scholarships(params) {
  const q = params.get('q')
  if (q === null) return list(params.get('country') === 'DE' || !params.size ? [row] : [])
  const understood = {
    ...nothing,
    country: q.includes('德國') ? 'DE' : null,
    degree: q.includes('碩士') ? 'master' : null,
    q: q.replace('德國', '').replace('碩士', '').trim(),
  }
  if (understood.q === '') return list([row], understood)
  // 剩下的關鍵字找不到東西
  const country = understood.country ?? params.get('country')
  const alternatives = country ? [{ kind: 'country', value: country, count: 61 }] : []
  return list([], understood, alternatives)
}

const FAKE_API = { '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' }, '/api/scholarships': scholarships }

let browser, app
before(async () => {
  app = await serveBuiltApp(FAKE_API)
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

const open = async (path) => {
  const page = await browser.newPage({ viewport: { width: 1024, height: 900 } })
  await page.goto(`${app.url}${path}`)
  return page
}
const search = (page) => new URL(page.url()).searchParams

test('列表頁搜「德國」：網址換成國家篩選，地點選單顯示德國', async () => {
  const page = await open(`scholarships?${new URLSearchParams({ q: '德國' })}`)
  await page.waitForURL((url) => url.searchParams.get('country') === 'DE')
  assert.equal(search(page).get('q'), null)
  const country = page.getByRole('combobox', { name: '地點', exact: true })
  await page.waitForFunction(() => document.querySelector('[role="combobox"]')?.textContent?.includes('德國'))
  assert.match(await country.textContent(), /德國/)
  await page.close()
})

test('首頁搜「德國碩士」：和列表頁一樣變成國家＋學位篩選', async () => {
  const page = await open('')
  await page.getByRole('searchbox', { name: '搜尋獎學金' }).fill('德國碩士')
  await page.getByRole('button', { name: '找獎學金' }).click()
  await page.waitForURL((url) => url.searchParams.get('country') === 'DE')
  assert.deepEqual([search(page).get('degree'), search(page).get('q')], ['master', null])
  // 網址先變、按鈕下一次畫面更新才亮：先等它出現再數（CI 比較慢，直接數會數到 0）
  const master = page.getByRole('combobox', { name: '學位', exact: true }).filter({ hasText: '碩士' })
  await master.waitFor()
  assert.equal(await master.count(), 1)
  await page.close()
})

test('0 筆而且是好幾個條件加起來：列出每個條件單獨的筆數與連結', async () => {
  const page = await open(`scholarships?${new URLSearchParams({ q: '德國 zzz' })}`)
  const link = page.getByRole('link', { name: '可以去德國的有 61 筆' })
  await link.waitFor()
  // 筆數不含「只看開放中」，所以連結要寫 open=0（#114 起沒寫 open 就是只看開放中）
  assert.equal(await link.getAttribute('href'), '/scholarships?country=DE&open=0')
  await page.close()
})

test('0 筆而且什麼都沒認出來：顯示可以直接點的例子', async () => {
  const page = await open('scholarships?q=zzz')
  await page.getByRole('link', { name: '德國' }).waitFor()
  const examples = await Promise.all(['德國', '碩士', '資工'].map((name) => page.getByRole('link', { name, exact: true }).getAttribute('href')))
  assert.deepEqual(examples, ['德國', '碩士', '資工'].map((q) => `/scholarships?${new URLSearchParams({ q })}`))
  await page.close()
})

test('手機寬度：出路與例子的連結至少 44px 高，好點', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  await page.goto(`${app.url}scholarships?q=zzz`)
  await page.getByRole('link', { name: '資工', exact: true }).waitFor()
  const heights = await Promise.all(['德國', '碩士', '資工'].map(async (name) => (await page.getByRole('link', { name, exact: true }).boundingBox()).height))
  assert.ok(heights.every((height) => height >= 44), `連結高度 ${heights.join('、')}px`)
  await page.close()
})
