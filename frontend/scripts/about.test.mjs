// 關於頁與訪客導覽的版面（對建置好的網頁，用真的 Chrome 與真的視窗寬度）。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'
import { checkLayout } from './check-ui.mjs'

let browser, app
before(async () => {
  app = await serveBuiltApp({ '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' }, '/api/scholarships': { rows: [], scores_outdated: false, semantic: false, understood: null, alternatives: [] } })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  app?.close()
})

test('關於頁在四種寬度都沒有水平捲軸', async () => {
  assert.deepEqual(await checkLayout(browser, `${app.url}about`), [])
})

test('手機寬度：首頁與關於頁的導覽連結都在同一排，至少 44px 高', async () => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  for (const path of ['', 'about']) {
    await page.goto(`${app.url}${path}`, { waitUntil: 'networkidle' })
    const nav = page.getByRole('navigation', { name: '主要導覽' })
    const list = await nav.getByRole('link', { name: '獎學金', exact: true }).boundingBox()
    const about = await nav.getByRole('link', { name: '關於' }).boundingBox()
    assert.equal(list.y, about.y)
    assert.ok(list.height >= 44 && about.height >= 44)
  }
  await page.close()
})
