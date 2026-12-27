// 流量統計（Vercel Web Analytics）只出現在 Vercel 的正式網站：本機、測試、預覽網址都不載入（issue #178）。
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { test } from 'node:test'

const FRONTEND = path.resolve(import.meta.dirname, '..')

// 用指定的 VERCEL_ENV 真的建置一次，回傳 index.html
function builtHtml(vercelEnv) {
  const out = mkdtempSync(path.join(tmpdir(), 'analytics-'))
  const env = { ...process.env, VERCEL_ENV: vercelEnv }
  if (vercelEnv === undefined) delete env.VERCEL_ENV
  try {
    execFileSync(process.execPath, ['node_modules/vite/bin/vite.js', 'build', '--outDir', out, '--emptyOutDir'], { cwd: FRONTEND, env, stdio: 'pipe' })
    return readFileSync(path.join(out, 'index.html'), 'utf8')
  } finally {
    rmSync(out, { recursive: true })
  }
}

test('正式網站載入一次流量統計的程式', () => {
  assert.equal(builtHtml('production').split('src="/_vercel/insights/script.js"').length - 1, 1)
})

test('本機與預覽網址不載入流量統計', () => {
  assert.doesNotMatch(builtHtml(undefined), /_vercel/)
  assert.doesNotMatch(builtHtml('preview'), /_vercel/)
})
