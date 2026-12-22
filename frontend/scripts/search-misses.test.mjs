// 紀錄頁的「搜不到排行」（issue #118，對建置好的網頁，用真的 Chrome）。先跑 npm run build。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { serveBuiltApp } from './built-app.mjs'

const API = {
  '/api/costs': { month_ntd: 1, cap_ntd: 500, by_feature: [], by_day: [] },
  '/api/agent-runs': [],
  '/api/field-tags/unmapped': [],
  '/api/search-misses': [
    { query: 'iceland design', count: 7, last_seen_at: '2026-12-19T04:30:00Z' },
    { query: 'malta', count: 2, last_seen_at: '2026-12-18T01:00:00Z' },
  ],
}

let browser, ownerApp, visitorApp
before(async () => {
  ownerApp = await serveBuiltApp({ ...API, '/api/auth/me': { authenticated: true, user: { id: 1, email: 'owner@example.com', role: 'admin' }, auth_mode: 'google' } })
  visitorApp = await serveBuiltApp({ ...API, '/api/auth/me': { authenticated: false, user: null, auth_mode: 'google' } })
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser?.close()
  ownerApp?.close()
  visitorApp?.close()
})

test('管理員在紀錄頁看到搜不到排行：字、次數、最後一次被搜的時間', async () => {
  const page = await browser.newPage()
  await page.goto(`${ownerApp.url}logs`)
  const ranking = page.getByRole('region', { name: '搜不到排行' })
  await ranking.getByText('iceland design').waitFor()
  const rows = await ranking.getByRole('listitem').allInnerTexts()
  assert.equal(rows.length, 2)
  assert.match(rows[0], /iceland design[\s\S]*7 次[\s\S]*2026\/12\/19 12:30/) // 台灣時間
  assert.match(rows[1], /malta[\s\S]*2 次/)
  await page.close()
})

test('訪客開紀錄頁網址看到「找不到這個頁面」，看不到排行', async () => {
  const page = await browser.newPage()
  await page.goto(`${visitorApp.url}logs`)
  await page.getByRole('heading', { name: '找不到這個頁面' }).waitFor()
  assert.equal(await page.getByText('iceland design').count(), 0)
  await page.close()
})
