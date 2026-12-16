// check:ui 自己的測試：用三個寫在網址裡的小頁面，確認版面檢查抓得到水平捲軸。
// 執行：node --test "scripts/*.test.mjs"
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { checkLayout } from './check-ui.mjs'

// 把一小段 HTML 變成可以直接打開的網址（data: 網址），不需要啟動任何伺服器
const pageWith = (body) =>
  `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><meta name="viewport" content="width=device-width"><body style="margin:0">${body}</body>`)}`

let browser
before(async () => {
  browser = await chromium.launch({ channel: 'chrome' })
})
after(async () => {
  await browser.close()
})

test('內容跟著螢幕寬度的頁面沒有問題', async () => {
  const problems = await checkLayout(browser, pageWith('<div style="width:100%">內容</div>'))
  assert.deepEqual(problems, [])
})

test('內容比所有螢幕都寬時，四種寬度都回報水平捲軸', async () => {
  const problems = await checkLayout(browser, pageWith('<div style="width:2000px">內容</div>'))
  assert.equal(problems.length, 4)
  assert.match(problems[0], /375px.*水平捲軸/)
})

test('只有手機放不下時，只回報手機寬度', async () => {
  const problems = await checkLayout(browser, pageWith('<div style="width:500px">內容</div>'))
  assert.equal(problems.length, 1)
  assert.match(problems[0], /375px/)
})
