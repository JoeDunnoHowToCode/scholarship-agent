// UI 截圖（門檻 11：改到 UI 的 PR 要附截圖，截圖只留本機）。
// 用法：node scripts/screenshot.mjs --pr <PR 編號> <網址> [<網址> ...]
// 每個網址拍四張：桌面寬度 1280 與手機寬度 375，各拍淺色與深色（深色的檔名多 -dark）。
// 存到主目錄（不是 worktree）的 .screenshots/pr-<編號>/，worktree 刪掉後截圖還在。
// 用 playwright-core 搭配本機已安裝的 Google Chrome，不另外下載瀏覽器。
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { chromium } from 'playwright-core'

const args = process.argv.slice(2)
const prIndex = args.indexOf('--pr')
const pr = prIndex >= 0 ? args[prIndex + 1] : undefined
const urls = args.filter((_, i) => i !== prIndex && i !== prIndex + 1)
if (!pr || urls.length === 0) {
  console.error('用法：node scripts/screenshot.mjs --pr <PR 編號> <網址> [<網址> ...]')
  process.exit(2)
}

// git 的共用資料夾在主目錄的 .git；它的上一層就是主目錄，不管現在在哪個 worktree
const commonDir = execFileSync('git', ['rev-parse', '--path-format=absolute', '--git-common-dir'], { encoding: 'utf8' }).trim()
const outDir = path.join(path.dirname(commonDir), '.screenshots', `pr-${pr}`)
mkdirSync(outDir, { recursive: true })

const viewports = [
  { name: 'desktop', width: 1280, height: 800 },
  { name: 'mobile', width: 375, height: 812 },
]
const browser = await chromium.launch({ channel: 'chrome' })
try {
  for (const url of urls) {
    // 檔名用網址路徑：http://127.0.0.1:5173/scholarships/3 → scholarships-3
    const slug = new URL(url).pathname.replace(/^\/|\/$/g, '').replace(/[^a-zA-Z0-9]+/g, '-') || 'home'
    for (const vp of viewports) {
      for (const scheme of ['light', 'dark']) {
        // colorScheme 讓頁面以為系統是淺色或深色，網站會套用對應的配色
        const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height }, colorScheme: scheme })
        await page.goto(url, { waitUntil: 'networkidle' })
        const file = path.join(outDir, `${slug}-${vp.name}${scheme === 'dark' ? '-dark' : ''}.png`)
        await page.screenshot({ path: file, fullPage: true })
        await page.close()
        console.log(file)
      }
    }
  }
} finally {
  await browser.close()
}
