// screenshot-gallery.mjs 的測試：分組、分頁限制，以及真的用暫存 git repo 跑一次 CLI。
// 執行：node --test "scripts/*.test.mjs"
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

import {
  MAX_BYTES_PER_PAGE,
  MAX_IMAGES_PER_PAGE,
  groupFor,
  paginate,
  renderHtml,
} from './screenshot-gallery.mjs'

const scriptPath = fileURLToPath(new URL('./screenshot-gallery.mjs', import.meta.url))
const small = (name) => ({ name, size: 1000, group: groupFor(name) })

test('檔名依桌機／手機與淺色／深色分組，認不出來的放其他', () => {
  assert.equal(groupFor('home-desktop.png'), 'desktop-light')
  assert.equal(groupFor('home-desktop-dark.png'), 'desktop-dark')
  assert.equal(groupFor('home-mobile.png'), 'mobile-light')
  assert.equal(groupFor('home-mobile-dark.png'), 'mobile-dark')
  assert.equal(groupFor('weird.png'), 'other')
})

test('每頁最多 32 張圖，第 33 張換到下一頁', () => {
  const items = Array.from({ length: MAX_IMAGES_PER_PAGE + 1 }, (_, i) => small(`p-${i}-desktop.png`))
  const pages = paginate(items)
  assert.equal(pages.length, 2)
  assert.equal(pages[0].length, MAX_IMAGES_PER_PAGE)
  assert.equal(pages[1].length, 1)
})

test('圖片合計超過 16 MB 就分到下一頁', () => {
  // 每張 4 MB，4 張剛好 16 MB；第 5 張要換頁
  const items = Array.from({ length: 5 }, (_, i) => ({ name: `p-${i}-desktop.png`, size: 4 * 1024 * 1024, group: 'desktop-light' }))
  const pages = paginate(items)
  assert.equal(pages.length, 2)
  assert.equal(pages[0].length, 4)
  assert.equal(pages[1].length, 1)
  assert.ok(pages[0].reduce((sum, item) => sum + item.size, 0) <= MAX_BYTES_PER_PAGE)
})

test('單張超過 8 MB 或需要超過 8 頁時給出清楚錯誤', () => {
  assert.throws(
    () => paginate([{ name: 'huge-desktop.png', size: 9 * 1024 * 1024, group: 'desktop-light' }]),
    /超過單張 8 MB/,
  )
  const tooMany = Array.from({ length: MAX_IMAGES_PER_PAGE * 8 + 1 }, (_, i) => small(`p-${i}-desktop.png`))
  assert.throws(() => paginate(tooMany), /超過回覆最多 8 頁/)
})

test('HTML 依分組排列、用相對檔名且不把圖片寫成 base64', () => {
  const html = renderHtml({
    pr: 7,
    pageIndex: 0,
    pageCount: 1,
    items: [
      { name: 'b-mobile.png', scratchName: 'copied-b-mobile.png', group: 'mobile-light' },
      { name: 'a-desktop-dark.png', scratchName: 'copied-a.png', group: 'desktop-dark' },
      { name: 'a-desktop.png', scratchName: 'copied-c.png', group: 'desktop-light' },
    ],
  })
  assert.ok(html.indexOf('桌機／淺色') < html.indexOf('桌機／深色'))
  assert.ok(html.indexOf('桌機／深色') < html.indexOf('手機／淺色'))
  assert.ok(html.includes('<img src="copied-a.png"'))
  assert.ok(html.includes('PR #7 截圖'))
  assert.ok(!html.includes('data:image'))
  assert.ok(!html.includes('base64'))
})

test('CLI：複製截圖到 scratch、產生對照頁並印出 ::orca-visual', () => {
  const tempRoot = mkdtempSync(path.join(os.tmpdir(), 'screenshot-gallery-'))
  try {
    const repo = path.join(tempRoot, 'repo')
    const scratch = path.join(tempRoot, 'scratch')
    mkdirSync(path.join(repo, '.screenshots', 'pr-7'), { recursive: true })
    mkdirSync(scratch, { recursive: true })
    spawnSync('git', ['init', '-q'], { cwd: repo })
    for (const name of ['home-desktop.png', 'home-desktop-dark.png', 'home-mobile.png', 'home-mobile-dark.png']) {
      writeFileSync(path.join(repo, '.screenshots', 'pr-7', name), Buffer.from('fake-png'))
    }

    const result = spawnSync(process.execPath, [scriptPath, '--pr', '7'], {
      cwd: repo,
      env: { ...process.env, ORCA_CHAT_SCRATCH_DIR: scratch },
      encoding: 'utf8',
    })
    assert.equal(result.status, 0, result.stderr)
    const match = /^::orca-visual\{file="([^"]+\.html)" title="PR #7 截圖"\}$/m.exec(result.stdout.trim())
    assert.ok(match, `stdout 應印出可貼的 ::orca-visual：${result.stdout}`)
    const htmlFile = path.join(scratch, match[1])
    assert.ok(existsSync(htmlFile))

    const html = readFileSync(htmlFile, 'utf8')
    for (const title of ['桌機／淺色', '桌機／深色', '手機／淺色', '手機／深色']) {
      assert.ok(html.includes(title), `HTML 應有分組 ${title}`)
    }
    const scratchFiles = readdirSync(scratch)
    const copied = scratchFiles.filter((name) => name.endsWith('.png'))
    assert.equal(copied.length, 4)
    for (const name of copied) {
      assert.ok(name.startsWith('pr-7-'), `複製的檔名要有新的前綴：${name}`)
      assert.ok(html.includes(`src="${name}"`), `HTML 應指向複製後的檔名 ${name}`)
    }
    assert.ok(!html.includes('data:image'))
  } finally {
    rmSync(tempRoot, { recursive: true, force: true })
  }
})

test('CLI：沒有設定 ORCA_CHAT_SCRATCH_DIR 時回傳錯誤與備援說明', () => {
  const tempRoot = mkdtempSync(path.join(os.tmpdir(), 'screenshot-gallery-no-scratch-'))
  try {
    const env = { ...process.env }
    delete env.ORCA_CHAT_SCRATCH_DIR
    const result = spawnSync(process.execPath, [scriptPath, '--pr', '7'], {
      cwd: tempRoot,
      env,
      encoding: 'utf8',
    })
    assert.equal(result.status, 2)
    assert.match(result.stderr, /ORCA_CHAT_SCRATCH_DIR/)
    assert.match(result.stderr, /直接貼重點截圖/)
  } finally {
    rmSync(tempRoot, { recursive: true, force: true })
  }
})

test('HTML：桌面與局部圖單欄寬版、手機圖最多 2 欄、含原生 details 1:1 原圖與路徑、無 script 且隱藏空分組', () => {
  const html = renderHtml({
    pr: 194,
    pageIndex: 0,
    pageCount: 1,
    items: [
      {
        name: 'home-header-desktop.png',
        fullPath: '/repo/.screenshots/pr-194/home-header-desktop.png',
        scratchName: 'copied-header.png',
        group: 'desktop-light',
      },
      {
        name: 'card-crop.png',
        fullPath: '/repo/.screenshots/pr-194/card-crop.png',
        scratchName: 'copied-crop.png',
        group: 'other',
      },
      {
        name: 'home-mobile.png',
        fullPath: '/repo/.screenshots/pr-194/home-mobile.png',
        scratchName: 'copied-mobile.png',
        group: 'mobile-light',
      },
    ],
  })

  // 不得包含 script 或內嵌 base64 圖片
  assert.ok(!/<script\b/i.test(html), 'Orca 本機圖片內嵌頁不得包含 <script>')
  assert.ok(!html.includes('data:image'))
  assert.ok(!html.includes('base64'))

  // 空分組標題不應出現（此例沒有 desktop-dark、mobile-dark）
  assert.ok(html.includes('桌機／淺色（1）'))
  assert.ok(html.includes('手機／淺色（1）'))
  assert.ok(html.includes('其他（1）'))
  assert.ok(!html.includes('桌機／深色'))
  assert.ok(!html.includes('手機／深色'))

  // 桌面／局部圖單欄寬版、手機圖最多 2 欄
  assert.match(html, /\.grid-wide\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/)
  assert.match(html, /\.grid-mobile\s*\{[^}]*grid-template-columns:\s*repeat\(2,/)
  assert.match(html, /桌機／淺色（1）<\/h2><div class="grid grid-wide">/)
  assert.match(html, /其他（1）<\/h2><div class="grid grid-wide">/)
  assert.match(html, /手機／淺色（1）<\/h2><div class="grid grid-mobile">/)

  // 每張圖都附原生 <details> 展開 1:1 原始像素（橫向可捲動、max-width: none）並顯示圖檔路徑
  assert.match(html, /overflow-x:\s*auto/)
  assert.match(html, /max-width:\s*none/)
  assert.equal((html.match(/<details\b/g) || []).length, 3)
  assert.ok(html.includes('/repo/.screenshots/pr-194/home-header-desktop.png'))
  assert.ok(html.includes('/repo/.screenshots/pr-194/card-crop.png'))
  assert.ok(html.includes('/repo/.screenshots/pr-194/home-mobile.png'))
})

test('HTML：預覽圖用 max-width 100% 避免將小元件裁切圖強制拉大變模糊', () => {
  const html = renderHtml({
    pr: 194,
    pageIndex: 0,
    pageCount: 1,
    items: [
      {
        name: 'bell-crop-desktop.png',
        fullPath: '/repo/.screenshots/pr-194/bell-crop-desktop.png',
        scratchName: 'copied-bell.png',
        group: 'desktop-light',
      },
    ],
  })

  const ruleMatch = /img\.preview\s*\{([^}]*)\}/.exec(html)
  assert.ok(ruleMatch, '應定義 img.preview 樣式規則')
  const previewCss = ruleMatch[1]
  assert.match(previewCss, /max-width:\s*100%/)
  assert.doesNotMatch(previewCss, /(^|[;\s])width:\s*100%/)
})

