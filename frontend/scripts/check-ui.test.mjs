// check:ui 自己的測試：用三個寫在網址裡的小頁面，確認版面檢查抓得到水平捲軸。
// 執行：node --test "scripts/*.test.mjs"
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

import { checkContrast, checkLayout } from './check-ui.mjs'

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

// 一個只有顏色變數的小頁面；想測哪個變數就用 change 蓋掉它（設成空字串代表沒有定義）
const pageWithColors = (change = {}) => {
  const colors = {
    '--background': '#F3EFE8', '--foreground': '#2B2A27', '--card': '#FFFFFF', '--muted': '#E4EEE7',
    '--muted-foreground': '#625B50', '--primary': '#0F3B30', '--primary-foreground': '#F6F1E7',
    '--brand-text': '#2F6B4F', '--highlight': '#A8432A', '--cta': '#A8432A', '--route': '#F0A27F',
    ...change,
  }
  const css = Object.entries(colors).filter(([, value]) => value).map(([name, value]) => `${name}:${value}`).join(';')
  return pageWith(`<style>:root{${css}}</style>內容`)
}

test('設計系統的配色對比都足夠時沒有問題', async () => {
  assert.deepEqual(await checkContrast(browser, pageWithColors()), [])
})

test('文字顏色太淡時，淺色與深色各回報一次，並寫出是哪一組', async () => {
  const problems = await checkContrast(browser, pageWithColors({ '--route': '#1F5547' }))
  assert.equal(problems.length, 2)
  assert.match(problems[0], /淺色.*--route.*--primary.*對比/)
  assert.match(problems[1], /深色/)
})

test('顏色變數沒有定義時回報變數名稱', async () => {
  const problems = await checkContrast(browser, pageWithColors({ '--brand-text': '' }))
  assert.ok(problems.length > 0)
  assert.match(problems[0], /--brand-text 沒有定義/)
})
