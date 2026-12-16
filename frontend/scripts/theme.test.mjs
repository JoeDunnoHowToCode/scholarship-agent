// 對「建置好的網頁」做的檢查：配色對比、主要按鈕的樣子。先跑 npm run build，再跑 npm run test:scripts。
// 這裡自己開一個只在這台機器上的小伺服器：網頁檔案來自 dist/，/api 一律回假的資料，不會連到真的後端。
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import path from 'node:path'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { checkContrast } from './check-ui.mjs'

const DIST = path.resolve(import.meta.dirname, '../dist')
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }
// 訪客看到的最少資料：沒有登入、獎學金列表是空的
const FAKE_API = {
  '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' },
  '/api/scholarships': { rows: [], scores_outdated: false, semantic: false },
}

let browser, server, home
before(async () => {
  assert.ok(existsSync(path.join(DIST, 'index.html')), '找不到 dist/index.html，請先執行 npm run build')
  server = createServer((request, response) => {
    const { pathname } = new URL(request.url, 'http://localhost')
    if (pathname.startsWith('/api/')) {
      const body = FAKE_API[pathname]
      response.writeHead(body ? 200 : 404, { 'Content-Type': 'application/json' })
      return response.end(JSON.stringify(body ?? { detail: '測試沒有準備這支 API' }))
    }
    // 找不到的路徑一律給 index.html（和正式環境一樣，路由交給前端）
    const file = path.join(DIST, pathname)
    const found = file.startsWith(DIST) && existsSync(file) && path.extname(file) ? file : path.join(DIST, 'index.html')
    response.writeHead(200, { 'Content-Type': TYPES[path.extname(found)] ?? 'application/octet-stream' })
    response.end(readFileSync(found))
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  home = `http://127.0.0.1:${server.address().port}/`
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  server?.close()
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
  await page.goto(home, { waitUntil: 'networkidle' })
  // 首頁的「搜尋」是這一頁的主要按鈕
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
