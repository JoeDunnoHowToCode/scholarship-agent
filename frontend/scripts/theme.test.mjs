// 對「建置好的網頁」做的檢查：配色對比、主要按鈕的樣子。先跑 npm run build，再跑 npm run test:scripts。
// 網頁由 built-app.mjs 的本機小伺服器提供，/api 回的是下面的假資料，不會連到真的後端。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkContrast } from './check-ui.mjs'

// 訪客看到的最少資料：沒有登入、獎學金列表是空的
const FAKE_API = {
  '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
  '/api/scholarships': { rows: [], scores_outdated: false, semantic: false, understood: null, alternatives: [] },
}

let browser, app, home
before(async () => {
  app = await serveBuiltApp(FAKE_API)
  home = app.url
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

test('網站的配色在淺色與深色下，設計系統的 10 組文字對比都足夠', async () => {
  assert.deepEqual(await checkContrast(browser, home), [])
})

test('內文字體是 Noto Sans TC，載不到時退回系統的中文字體', async () => {
  const page = await browser.newPage()
  await page.goto(home, { waitUntil: 'networkidle' })
  const fonts = await page.evaluate(() => getComputedStyle(document.body).fontFamily)
  await page.close()
  assert.match(fonts, /^"?Noto Sans TC"?, .*PingFang TC.*sans-serif$/)
})

test('主要按鈕是膠囊形、至少 44px 高、赭紅底白字', async () => {
  const page = await browser.newPage()
  await page.goto(`${home}scholarships`, { waitUntil: 'networkidle' })
  // 列表頁的「搜尋」是這一頁的主要按鈕（段 3 起列表從首頁搬到 /scholarships）
  const button = await page.getByRole('button', { name: '搜尋' }).evaluate((element) => {
    const style = getComputedStyle(element)
    const probe = document.body.appendChild(document.createElement('span'))
    probe.style.backgroundColor = 'var(--cta)'
    const cta = getComputedStyle(probe).backgroundColor
    probe.style.backgroundColor = '#ffffff'
    const white = getComputedStyle(probe).backgroundColor
    probe.remove()
    return { height: element.getBoundingClientRect().height, radius: parseFloat(style.borderTopLeftRadius), isCta: style.backgroundColor === cta, isWhiteText: style.color === white }
  })
  await page.close()
  assert.ok(button.height >= 44, `高度只有 ${button.height}px`)
  assert.ok(button.radius >= button.height / 2, `圓角 ${button.radius}px 不到高度的一半`)
  assert.ok(button.isCta, '底色不是 --cta')
  assert.ok(button.isWhiteText, '字不是白色')
})
