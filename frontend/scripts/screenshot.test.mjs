// screenshot.mjs 的測試：參數解析、元件裁切邊界、檔名規則，以及找不到 selector 時直接報錯不退回拍整頁。
// 執行：node --test scripts/screenshot.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readdirSync, rmSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

import { buildFilename, computeClip, parseArgs } from './screenshot.mjs'

const scriptPath = fileURLToPath(new URL('./screenshot.mjs', import.meta.url))

test('parseArgs：不加新參數時維持向後相容（雙尺寸、淺深雙色、full、pad 24）', () => {
  const parsed = parseArgs(['--pr', '194', 'http://127.0.0.1:5173/scholarships'])
  assert.equal(parsed.pr, '194')
  assert.deepEqual(parsed.urls, ['http://127.0.0.1:5173/scholarships'])
  assert.equal(parsed.selector, null)
  assert.equal(parsed.pad, 24)
  assert.equal(parsed.viewport, 'both')
  assert.equal(parsed.theme, 'both')
  assert.equal(parsed.mode, 'full')
  assert.equal(parsed.name, null)
})

test('parseArgs：解析所有分級截圖新參數與多個網址', () => {
  const parsed = parseArgs([
    '--pr', '194',
    '--selector', '.card',
    '--pad', '12',
    '--viewport', 'desktop',
    '--theme', 'light',
    '--mode', 'viewport',
    '--name', 'Header Card',
    'http://127.0.0.1:5173/',
    'http://127.0.0.1:5173/about',
  ])
  assert.equal(parsed.selector, '.card')
  assert.equal(parsed.pad, 12)
  assert.equal(parsed.viewport, 'desktop')
  assert.equal(parsed.theme, 'light')
  assert.equal(parsed.mode, 'viewport')
  assert.equal(parsed.name, 'Header Card')
  assert.deepEqual(parsed.urls, ['http://127.0.0.1:5173/', 'http://127.0.0.1:5173/about'])
})

test('parseArgs：缺少必填或參數不合法時丟出錯誤', () => {
  assert.throws(() => parseArgs(['--pr', '194']), /網址/)
  assert.throws(() => parseArgs(['http://127.0.0.1:5173/']), /--pr/)
  assert.throws(() => parseArgs(['--pr', '194', '--viewport', 'tablet', 'http://127.0.0.1:5173/']), /--viewport/)
  assert.throws(() => parseArgs(['--pr', '194', '--theme', 'sepia', 'http://127.0.0.1:5173/']), /--theme/)
  assert.throws(() => parseArgs(['--pr', '194', '--mode', 'crop', 'http://127.0.0.1:5173/']), /--mode/)
  assert.throws(() => parseArgs(['--pr', '194', '--pad', '-4', 'http://127.0.0.1:5173/']), /--pad/)
  assert.throws(() => parseArgs(['--pr', '194', '--pad', 'abc', 'http://127.0.0.1:5173/']), /--pad/)
  assert.throws(() => parseArgs(['--pr', '194', '--selector', '   ', 'http://127.0.0.1:5173/']), /--selector/)
  assert.throws(() => parseArgs(['--pr', '194', '--unknown', 'http://127.0.0.1:5173/']), /未知/)
})

test('computeClip：依 --pad 外擴並夾限在頁面邊界內', () => {
  assert.deepEqual(
    computeClip({ x: 100, y: 200, width: 300, height: 150 }, 24, { width: 1280, height: 900 }),
    { x: 76, y: 176, width: 348, height: 198 },
  )
  // 左上角與右下角超出邊界時夾回 0 與頁面寬高
  assert.deepEqual(
    computeClip({ x: 10, y: 5, width: 200, height: 100 }, 24, { width: 220, height: 120 }),
    { x: 0, y: 0, width: 220, height: 120 },
  )
})

test('computeClip：空範圍或完全超出邊界時丟出錯誤', () => {
  assert.throws(() => computeClip(null, 24, { width: 1280, height: 800 }), /範圍/)
  assert.throws(() => computeClip({ x: 10, y: 10, width: 0, height: 40 }, 24, { width: 1280, height: 800 }), /範圍/)
  assert.throws(() => computeClip({ x: 1400, y: 900, width: 100, height: 100 }, 24, { width: 1280, height: 800 }), /邊界/)
})

test('buildFilename：無 --name 維持原格式，有 --name 保留桌機手機與深色後綴', () => {
  assert.equal(buildFilename('http://127.0.0.1:5173/', 'desktop', 'light', null), 'home-desktop.png')
  assert.equal(buildFilename('http://127.0.0.1:5173/scholarships/3', 'mobile', 'dark', null), 'scholarships-3-mobile-dark.png')
  assert.equal(buildFilename('http://127.0.0.1:5173/scholarships', 'desktop', 'light', 'Filter Bar!'), 'scholarships-Filter-Bar-desktop.png')
})

test('CLI：找不到 --selector 時直接報錯退出且不產生截圖', () => {
  const tempRoot = mkdtempSync(path.join(os.tmpdir(), 'screenshot-missing-sel-'))
  try {
    spawnSync('git', ['init', '-q'], { cwd: tempRoot })
    const url = `data:text/html;charset=utf-8,${encodeURIComponent('<!doctype html><body><div id="exists">ok</div></body>')}`
    const result = spawnSync(
      process.execPath,
      [scriptPath, '--pr', '999', '--selector', '#does-not-exist', '--viewport', 'desktop', '--theme', 'light', url],
      { cwd: tempRoot, encoding: 'utf8' },
    )
    assert.notEqual(result.status, 0, '找不到 selector 時必須非 0 退出')
    assert.match(result.stderr, /#does-not-exist/)
    const outDir = path.join(tempRoot, '.screenshots', 'pr-999')
    const files = (() => {
      try {
        return readdirSync(outDir)
      } catch {
        return []
      }
    })()
    assert.deepEqual(files, [], '找不到 selector 時不可退回拍整頁')
  } finally {
    rmSync(tempRoot, { recursive: true, force: true })
  }
})
