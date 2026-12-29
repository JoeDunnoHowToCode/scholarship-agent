// UI 截圖對照頁（issue #153）：把 .screenshots/pr-<N>/ 的截圖整理成一頁 Orca 內嵌對照頁。
// 用法：ORCA_CHAT_SCRATCH_DIR 已設定時執行 node scripts/screenshot-gallery.mjs --pr <PR 編號>
// 行為：讀主目錄 .screenshots/pr-<N>/ 的 PNG → 複製到 ORCA_CHAT_SCRATCH_DIR 的新檔名 →
//       產出依「桌機／手機 × 淺色／深色」分組的 HTML（圖片用相對路徑，不 base64）→
//       印出可直接貼在回覆裡的 ::orca-visual{file="..." title="PR #<N> 截圖"}。
// Orca 對照頁限制：每頁最多 32 張圖、圖片合計 16 MB、單張 8 MB、回覆最多 8 頁。
import { execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { copyFileSync, existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const MAX_IMAGES_PER_PAGE = 32
export const MAX_BYTES_PER_PAGE = 16 * 1024 * 1024
export const MAX_IMAGE_BYTES = 8 * 1024 * 1024
export const MAX_PAGES = 8
export const MAX_HTML_BYTES = 512 * 1024

// 固定分組與顯示順序：桌機先於手機、淺色先於深色
const GROUPS = [
  { id: 'desktop-light', title: '桌機／淺色' },
  { id: 'desktop-dark', title: '桌機／深色' },
  { id: 'mobile-light', title: '手機／淺色' },
  { id: 'mobile-dark', title: '手機／深色' },
  { id: 'other', title: '其他' },
]
const GROUP_ORDER = Object.fromEntries(GROUPS.map((group, index) => [group.id, index]))

// 從檔名判斷分組：screenshot.mjs 產生的檔名是 <slug>-desktop.png / <slug>-mobile-dark.png
export function groupFor(filename) {
  const match = /-(desktop|mobile)(-dark)?\.png$/i.exec(filename)
  if (!match) return 'other'
  return `${match[1].toLowerCase()}-${match[2] ? 'dark' : 'light'}`
}

// 依分組與檔名排序，讓對照頁每次順序一致
export function sortScreenshots(items) {
  return [...items].sort((a, b) => {
    const groupDiff = GROUP_ORDER[a.group] - GROUP_ORDER[b.group]
    return groupDiff !== 0 ? groupDiff : a.name.localeCompare(b.name)
  })
}

// 分頁：每頁最多 32 張、圖片合計 16 MB；單張超過 8 MB 或超過 8 頁就丟出清楚的錯誤
export function paginate(items) {
  const sorted = sortScreenshots(items)
  const pages = []
  let current = []
  let currentBytes = 0

  for (const item of sorted) {
    if (item.size > MAX_IMAGE_BYTES) {
      throw new Error(`圖片 ${item.name} 是 ${formatMb(item.size)}，超過單張 8 MB 限制`)
    }
    const wouldOverflowCount = current.length >= MAX_IMAGES_PER_PAGE
    const wouldOverflowBytes = currentBytes + item.size > MAX_BYTES_PER_PAGE
    if (current.length > 0 && (wouldOverflowCount || wouldOverflowBytes)) {
      pages.push(current)
      current = []
      currentBytes = 0
    }
    current.push(item)
    currentBytes += item.size
  }
  if (current.length > 0) pages.push(current)

  if (pages.length > MAX_PAGES) {
    throw new Error(
      `截圖需要 ${pages.length} 頁，超過回覆最多 ${MAX_PAGES} 頁的限制；請先用 --pr 分批或刪掉重複的截圖`,
    )
  }
  return pages
}

function formatMb(bytes) {
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

// 產出一頁 HTML：只用內嵌 CSS 與 Orca 主題變數（附一般瀏覽器的 fallback），不引用外部程式庫且不含 <script>
export function renderHtml({ pr, pageIndex, pageCount, items }) {
  const grouped = new Map(GROUPS.map((group) => [group.id, []]))
  for (const item of items) grouped.get(item.group)?.push(item)

  const sections = GROUPS.map((group) => {
    const entries = grouped.get(group.id)
    if (entries.length === 0) return ''
    // 手機圖最多 2 欄；桌機與其他（局部／自訂）圖改單欄寬版顯示
    const gridClass = group.id.startsWith('mobile-') ? 'grid grid-mobile' : 'grid grid-wide'
    const cards = entries
      .map((item) => {
        const displayPath = item.fullPath || item.name
        return (
          `<figure><img src="${escapeHtml(item.scratchName)}" class="preview" alt="${escapeHtml(item.name)}" loading="lazy">` +
          `<figcaption>${escapeHtml(item.name)}</figcaption>` +
          `<details class="original"><summary>展開 1:1 原始像素</summary>` +
          `<p class="path">${escapeHtml(displayPath)}</p>` +
          `<div class="original-scroll"><img src="${escapeHtml(item.scratchName)}" alt="${escapeHtml(item.name)}（1:1 原圖）" loading="lazy"></div>` +
          `</details></figure>`
        )
      })
      .join('\n')
    return `<section><h2>${escapeHtml(group.title)}（${entries.length}）</h2><div class="${gridClass}">\n${cards}\n</div></section>`
  })
    .filter(Boolean)
    .join('\n')

  const pageLabel = pageCount > 1 ? `（第 ${pageIndex + 1}／${pageCount} 頁）` : ''
  return `<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR #${escapeHtml(pr)} 截圖${escapeHtml(pageLabel)}</title>
<style>
  body {
    margin: 0;
    background: var(--background, #fff);
    color: var(--foreground, #171717);
    font-family: var(--font-sans, system-ui, sans-serif);
  }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .summary { margin: 0 0 16px; color: var(--muted-foreground, #666); font-size: 14px; }
  section { margin: 0 0 20px; }
  h2 { font-size: 16px; margin: 0 0 8px; }
  .grid { display: grid; gap: 16px; }
  .grid-wide { grid-template-columns: minmax(0, 1fr); }
  .grid-mobile { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  @media (max-width: 640px) {
    .grid-mobile { grid-template-columns: minmax(0, 1fr); }
  }
  figure { margin: 0; min-width: 0; }
  img.preview {
    display: block;
    /* 用 max-width 避免把小元件裁切圖強制拉大變模糊，桌機寬圖仍會等比縮放 */
    max-width: 100%;
    height: auto;
    border: 1px solid var(--border, #ddd);
    border-radius: var(--radius, 8px);
    background: var(--card, #fff);
  }
  figcaption { margin-top: 4px; font-size: 12px; color: var(--muted-foreground, #666); word-break: break-all; }
  details.original { margin-top: 6px; font-size: 12px; color: var(--muted-foreground, #666); }
  details.original summary { cursor: pointer; }
  details.original .path { margin: 6px 0; font-family: ui-monospace, monospace; word-break: break-all; }
  .original-scroll {
    overflow-x: auto;
    border: 1px solid var(--border, #ddd);
    border-radius: var(--radius, 8px);
    background: var(--card, #fff);
  }
  .original-scroll img {
    display: block;
    width: auto;
    max-width: none;
    height: auto;
  }
</style>
</head>
<body>
<h1>PR #${escapeHtml(pr)} 截圖${escapeHtml(pageLabel)}</h1>
<p class="summary">共 ${items.length} 張，依桌機／手機 × 淺色／深色分組。</p>
${sections}
</body>
</html>
`
}

function sanitizeForFilename(text) {
  return text.replace(/[^a-zA-Z0-9._-]+/g, '-')
}

export function parsePrArg(argv) {
  const index = argv.indexOf('--pr')
  if (index < 0 || !argv[index + 1]) {
    throw new Error('用法：node scripts/screenshot-gallery.mjs --pr <PR 編號>')
  }
  const value = argv[index + 1]
  if (!/^\d+$/.test(value)) {
    throw new Error(`--pr 需要數字，收到「${value}」`)
  }
  return value
}

function main() {
  const pr = parsePrArg(process.argv.slice(2))
  const scratchDir = process.env.ORCA_CHAT_SCRATCH_DIR
  if (!scratchDir) {
    throw new Error(
      '沒有設定 ORCA_CHAT_SCRATCH_DIR，無法建立 Orca 對照頁；備援方式：在對話直接貼重點截圖，PR 的「## 截圖」照固定欄位填寫',
    )
  }
  if (!existsSync(scratchDir)) mkdirSync(scratchDir, { recursive: true })

  // git 的共用資料夾在主目錄的 .git；它的上一層就是主目錄，不管現在在哪個 worktree
  const commonDir = execFileSync('git', ['rev-parse', '--path-format=absolute', '--git-common-dir'], {
    encoding: 'utf8',
  }).trim()
  const sourceDir = path.join(path.dirname(commonDir), '.screenshots', `pr-${pr}`)
  if (!existsSync(sourceDir)) {
    throw new Error(`找不到截圖資料夾 ${sourceDir}；請先跑 node scripts/screenshot.mjs --pr ${pr} <網址>`)
  }

  const files = readdirSync(sourceDir)
    .filter((name) => name.toLowerCase().endsWith('.png'))
    .sort()
  if (files.length === 0) {
    throw new Error(`${sourceDir} 裡沒有 PNG 截圖`)
  }

  const items = files.map((name) => {
    const fullPath = path.join(sourceDir, name)
    return { name, fullPath, size: statSync(fullPath).size, group: groupFor(name) }
  })
  const pages = paginate(items)

  // 每次執行用新的前綴，避免覆蓋 scratch 資料夾裡舊的截圖與 HTML
  const runId = `${Date.now().toString(36)}-${randomBytes(3).toString('hex')}`
  for (const item of items) {
    item.scratchName = `pr-${pr}-${runId}-${sanitizeForFilename(item.name)}`
    copyFileSync(item.fullPath, path.join(scratchDir, item.scratchName))
  }

  const visualLines = []
  pages.forEach((pageItems, pageIndex) => {
    const fileName = `pr-${pr}-gallery-${runId}-${pageIndex + 1}.html`
    const html = renderHtml({ pr, pageIndex, pageCount: pages.length, items: pageItems })
    const htmlBytes = Buffer.byteLength(html, 'utf8')
    if (htmlBytes > MAX_HTML_BYTES) {
      throw new Error(`產生的 HTML 是 ${(htmlBytes / 1024).toFixed(0)} KB，超過 512 KB 限制`)
    }
    writeFileSync(path.join(scratchDir, fileName), html, 'utf8')
    const title = pages.length > 1 ? `PR #${pr} 截圖（第 ${pageIndex + 1}／${pages.length} 頁）` : `PR #${pr} 截圖`
    visualLines.push(`::orca-visual{file="${fileName}" title="${title}"}`)
  })

  for (const line of visualLines) console.log(line)
}

// 只有直接執行這支腳本時才跑 CLI；被測試 import 時不會有副作用
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main()
  } catch (error) {
    console.error(`錯誤：${error instanceof Error ? error.message : String(error)}`)
    process.exit(2)
  }
}
