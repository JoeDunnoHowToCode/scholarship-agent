// 版面檢查（npm run check:ui）：開真的 Chrome 到各個網址，在四種寬度下檢查版面，並在淺色與深色下檢查文字對比。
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

// 設計系統規定要有足夠對比的組合：[字的顏色, 底的顏色]（MASTER.md 第 2 節的對比表）
const CONTRAST_PAIRS = [
  ['--foreground', '--background'],
  ['--muted-foreground', '--background'],
  ['--muted-foreground', '--card'],
  ['--brand-text', '--card'],
  ['--brand-text', '--muted'],
  ['--highlight', '--card'],
  ['--highlight', '--background'],
  ['#ffffff', '--cta'],
  ['--primary-foreground', '--primary'],
  ['--route', '--primary'],
]
const MIN_CONTRAST = 4.5 // WCAG AA 對一般文字的要求

// 在淺色與深色下，讀頁面上顏色變數實際算出來的顏色並計算對比；回傳問題清單
export async function checkContrast(browser, url) {
  const problems = []
  for (const [scheme, label] of [['light', '淺色'], ['dark', '深色']]) {
    // colorScheme 讓頁面以為系統是淺色或深色，網站會照自己的規則套用對應的配色
    const page = await browser.newPage({ colorScheme: scheme })
    await page.goto(url, { waitUntil: 'networkidle' })
    const results = await page.evaluate((pairs) => {
      const probe = document.body.appendChild(document.createElement('span'))
      const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
      // 變數裡可能是 #RRGGBB，也可能是 oklch(...)：畫一個點到畫布上，讀回來一定是 0–255 的紅綠藍
      const rgbOf = (color) => {
        if (color.startsWith('--')) {
          if (!getComputedStyle(document.documentElement).getPropertyValue(color).trim()) return null
          probe.style.color = `var(${color})`
          color = getComputedStyle(probe).color
        }
        canvas.clearRect(0, 0, 1, 1)
        canvas.fillStyle = color
        canvas.fillRect(0, 0, 1, 1)
        return [...canvas.getImageData(0, 0, 1, 1).data].slice(0, 3)
      }
      // WCAG 的相對亮度與對比公式
      const luminance = (rgb) => {
        const [r, g, b] = rgb.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
      }
      const out = pairs.map(([text, surface]) => {
        const [a, b] = [rgbOf(text), rgbOf(surface)]
        if (!a || !b) return { text, surface, missing: a ? surface : text }
        const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
        return { text, surface, ratio: (hi + 0.05) / (lo + 0.05) }
      })
      probe.remove()
      return out
    }, CONTRAST_PAIRS)
    const missing = new Set()
    for (const { text, surface, ratio, missing: name } of results) {
      if (name) missing.add(name)
      else if (ratio < MIN_CONTRAST) problems.push(`${url} ${label}：${text} 在 ${surface} 上的對比只有 ${ratio.toFixed(2)}（要 ≥ ${MIN_CONTRAST}）`)
    }
    for (const name of missing) problems.unshift(`${url} ${label}：顏色變數 ${name} 沒有定義`)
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
    for (const url of urls) problems.push(...(await checkLayout(browser, url)), ...(await checkContrast(browser, url)))
  } finally {
    await browser.close()
  }
  for (const problem of problems) console.error(problem)
  console.log(`check:ui：檢查 ${urls.length} 個網址、${WIDTHS.length} 種寬度，${problems.length} 個問題`)
  process.exit(problems.length === 0 ? 0 : 1)
}
