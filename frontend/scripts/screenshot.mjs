// UI 截圖（依改動分級，見 AGENTS.md 與 ADR-172；截圖只留本機）。
// 用法：node scripts/screenshot.mjs --pr <PR 編號> [選項] <網址> [<網址> ...]
// 不加新參數時維持向後相容：每個網址拍四張（桌機 1280 與手機 375 × 淺色與深色，fullPage）。
// 選項：
//   --selector <CSS>            只拍指定元件範圍（找不到直接報錯退出，不退回拍整頁）
//   --pad <px>                  元件裁切外擴像素（預設 24，會夾限在頁面範圍內）
//   --viewport desktop|mobile|both  預設 both
//   --theme light|dark|both     預設 both
//   --mode full|viewport        整頁或目前視窗（預設 full）
//   --name <label>              在檔名加上標籤，方便區分多張截圖
// 存到主目錄（不是 worktree）的 .screenshots/pr-<編號>/，worktree 刪掉後截圖還在。
// 用 playwright-core 搭配本機已安裝的 Google Chrome，不另外下載瀏覽器。
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const USAGE =
  '用法：node scripts/screenshot.mjs --pr <PR 編號> [--selector <CSS>] [--pad <px>] [--viewport desktop|mobile|both] [--theme light|dark|both] [--mode full|viewport] [--name <label>] <網址> [<網址> ...]'

const VIEWPORTS = {
  desktop: { name: 'desktop', width: 1280, height: 800 },
  mobile: { name: 'mobile', width: 375, height: 812 },
}
const VALID_VIEWPORTS = new Set(['desktop', 'mobile', 'both'])
const VALID_THEMES = new Set(['light', 'dark', 'both'])
const VALID_MODES = new Set(['full', 'viewport'])

function requireValue(argv, index, flag) {
  const value = argv[index + 1]
  if (value === undefined || value.startsWith('--')) {
    throw new Error(`${flag} 缺少參數值\n${USAGE}`)
  }
  return value
}

export function parseArgs(argv) {
  let pr = null
  let selector = null
  let pad = 24
  let viewport = 'both'
  let theme = 'both'
  let mode = 'full'
  let name = null
  const urls = []

  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i]
    switch (token) {
      case '--pr':
        pr = requireValue(argv, i, '--pr')
        i += 1
        break
      case '--selector': {
        const value = requireValue(argv, i, '--selector').trim()
        if (!value) throw new Error('--selector 不可為空字串')
        selector = value
        i += 1
        break
      }
      case '--pad': {
        const raw = requireValue(argv, i, '--pad')
        const parsed = Number(raw)
        if (!/^\d+$/.test(raw) || !Number.isSafeInteger(parsed) || parsed < 0) {
          throw new Error(`--pad 必須是非負整數，收到「${raw}」`)
        }
        pad = parsed
        i += 1
        break
      }
      case '--viewport': {
        const value = requireValue(argv, i, '--viewport')
        if (!VALID_VIEWPORTS.has(value)) {
          throw new Error(`--viewport 只能是 desktop、mobile 或 both，收到「${value}」`)
        }
        viewport = value
        i += 1
        break
      }
      case '--theme': {
        const value = requireValue(argv, i, '--theme')
        if (!VALID_THEMES.has(value)) {
          throw new Error(`--theme 只能是 light、dark 或 both，收到「${value}」`)
        }
        theme = value
        i += 1
        break
      }
      case '--mode': {
        const value = requireValue(argv, i, '--mode')
        if (!VALID_MODES.has(value)) {
          throw new Error(`--mode 只能是 full 或 viewport，收到「${value}」`)
        }
        mode = value
        i += 1
        break
      }
      case '--name': {
        const value = requireValue(argv, i, '--name').trim()
        if (!value) throw new Error('--name 不可為空字串')
        name = value
        i += 1
        break
      }
      default:
        if (token.startsWith('--')) {
          throw new Error(`未知參數：${token}\n${USAGE}`)
        }
        urls.push(token)
        break
    }
  }

  if (!pr || !pr.trim()) {
    throw new Error(`缺少必填參數 --pr\n${USAGE}`)
  }
  if (urls.length === 0) {
    throw new Error(`至少需要一個網址\n${USAGE}`)
  }

  return { pr: pr.trim(), selector, pad, viewport, theme, mode, name, urls }
}

// 依 --pad 外擴元件框，並夾限在 [0, bounds.width] × [0, bounds.height]，避免截圖超出邊界報錯
export function computeClip(box, pad, bounds) {
  if (!box || box.width <= 0 || box.height <= 0) {
    throw new Error('找不到可截圖的元素範圍（元素沒有可見寬高）')
  }
  const x = Math.max(0, Math.floor(box.x - pad))
  const y = Math.max(0, Math.floor(box.y - pad))
  const right = Math.min(bounds.width, Math.ceil(box.x + box.width + pad))
  const bottom = Math.min(bounds.height, Math.ceil(box.y + box.height + pad))
  const width = right - x
  const height = bottom - y
  if (width <= 0 || height <= 0) {
    throw new Error('裁切範圍超出頁面邊界')
  }
  return { x, y, width, height }
}

function sanitizeSegment(text) {
  return text.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-+|-+$/g, '')
}

// 保留結尾 -(desktop|mobile)(-dark)?.png，讓 screenshot-gallery.mjs 能正確分組
export function buildFilename(url, viewportName, scheme, name) {
  const slug = sanitizeSegment(new URL(url).pathname) || 'home'
  const label = name ? sanitizeSegment(name) : ''
  const parts = [slug]
  if (label) parts.push(label)
  parts.push(viewportName)
  const suffix = scheme === 'dark' ? '-dark' : ''
  return `${parts.join('-')}${suffix}.png`
}

function selectedViewports(viewport) {
  if (viewport === 'both') return [VIEWPORTS.desktop, VIEWPORTS.mobile]
  return [VIEWPORTS[viewport]]
}

function selectedThemes(theme) {
  if (theme === 'both') return ['light', 'dark']
  return [theme]
}

async function captureElementClip(page, selector, pad, fullPage, vp) {
  const locator = page.locator(selector).first()
  if ((await locator.count()) === 0) {
    throw new Error(`找不到 --selector 指定的元素：${selector}`)
  }

  if (fullPage) {
    const box = await locator.evaluate((el) => {
      const rect = el.getBoundingClientRect()
      return {
        x: rect.left + window.scrollX,
        y: rect.top + window.scrollY,
        width: rect.width,
        height: rect.height,
      }
    })
    const bounds = await page.evaluate(() => ({
      width: Math.max(document.documentElement.scrollWidth, window.innerWidth),
      height: Math.max(document.documentElement.scrollHeight, window.innerHeight),
    }))
    return computeClip(box, pad, bounds)
  }

  await locator.scrollIntoViewIfNeeded()
  const box = await locator.boundingBox()
  return computeClip(box, pad, { width: vp.width, height: vp.height })
}

async function main() {
  const opts = parseArgs(process.argv.slice(2))

  // git 的共用資料夾在主目錄的 .git；它的上一層就是主目錄，不管現在在哪個 worktree
  const commonDir = execFileSync('git', ['rev-parse', '--path-format=absolute', '--git-common-dir'], {
    encoding: 'utf8',
  }).trim()
  const outDir = path.join(path.dirname(commonDir), '.screenshots', `pr-${opts.pr}`)
  const fullPage = opts.mode === 'full'

  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    for (const url of opts.urls) {
      for (const vp of selectedViewports(opts.viewport)) {
        for (const scheme of selectedThemes(opts.theme)) {
          // colorScheme 讓頁面以為系統是淺色或深色，網站會套用對應的配色
          const page = await browser.newPage({
            viewport: { width: vp.width, height: vp.height },
            colorScheme: scheme,
          })
          try {
            await page.goto(url, { waitUntil: 'networkidle' })
            const shotOptions = { fullPage }
            if (opts.selector) {
              shotOptions.clip = await captureElementClip(page, opts.selector, opts.pad, fullPage, vp)
            }
            mkdirSync(outDir, { recursive: true })
            const file = path.join(outDir, buildFilename(url, vp.name, scheme, opts.name))
            await page.screenshot({ path: file, ...shotOptions })
            console.log(file)
          } finally {
            await page.close()
          }
        }
      }
    }
  } finally {
    await browser.close()
  }
}

// 只有直接執行這支腳本時才跑 CLI；被測試 import 時不會有副作用
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(`錯誤：${error instanceof Error ? error.message : String(error)}`)
    process.exit(2)
  })
}
