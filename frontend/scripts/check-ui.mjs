// 版面檢查（npm run check:ui）：開真的 Chrome 到各個網址，在四種寬度下檢查版面。
// 用法：npm run check:ui -- <網址> [<網址> ...]
// 有問題時印出每一項並以代碼 1 結束，所以可以放進 CI。
// 用 playwright-core 搭配已安裝的 Google Chrome，不另外下載瀏覽器（和 screenshot.mjs 相同）。
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright-core'

// 設計系統規定要檢查的四種寬度（design-system/scholarship-agent/MASTER.md 第 6 節）
const WIDTHS = [375, 768, 1024, 1440]

// 檢查一個網址，回傳問題清單（每項一句話）；沒有問題就回傳空清單
export async function checkLayout(browser, url) {
  const problems = []
  for (const width of WIDTHS) {
    const page = await browser.newPage({ viewport: { width, height: 900 } })
    await page.goto(url, { waitUntil: 'networkidle' })
    // 內容寬度比看得到的寬度大，就代表頁面可以左右捲動
    const { content, visible } = await page.evaluate(() => ({
      content: document.documentElement.scrollWidth,
      visible: document.documentElement.clientWidth,
    }))
    if (content > visible) problems.push(`${url} 在 ${width}px 寬度出現水平捲軸（內容寬 ${content}px）`)
    await page.close()
  }
  return problems
}

// 只有直接執行這個檔案時才跑下面這段；被測試 import 時不跑
if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const urls = process.argv.slice(2)
  if (urls.length === 0) {
    console.error('用法：npm run check:ui -- <網址> [<網址> ...]')
    process.exit(2)
  }
  const browser = await chromium.launch({ channel: 'chrome' })
  const problems = []
  try {
    for (const url of urls) problems.push(...(await checkLayout(browser, url)))
  } finally {
    await browser.close()
  }
  for (const problem of problems) console.error(problem)
  console.log(`check:ui：檢查 ${urls.length} 個網址、${WIDTHS.length} 種寬度，${problems.length} 個問題`)
  process.exit(problems.length === 0 ? 0 : 1)
}
