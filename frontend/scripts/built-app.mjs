// 給 scripts/*.test.mjs 用：開一個只在這台機器上的小伺服器，提供建置好的網頁（dist/）。
// /api 的回應由測試自己給（fakeApi，固定物件或依網址參數回應的函式），沒給的一律回 404，不會連到真的後端。
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import path from 'node:path'

const DIST = path.resolve(import.meta.dirname, '../dist')
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }

// 回傳 { url, close }：url 是首頁的網址（結尾有 /），測試結束時呼叫 close()
export async function serveBuiltApp(fakeApi) {
  assert.ok(existsSync(path.join(DIST, 'index.html')), '找不到 dist/index.html，請先執行 npm run build')
  const server = createServer((request, response) => {
    const { pathname, searchParams } = new URL(request.url, 'http://localhost')
    if (pathname.startsWith('/api/')) {
      // 回應可以是固定的物件，或依網址參數決定回應的函式（例如搜尋字不同、回應不同）
      const entry = fakeApi[pathname]
      const body = typeof entry === 'function' ? entry(searchParams) : entry
      response.writeHead(body ? 200 : 404, { 'Content-Type': 'application/json' })
      return response.end(JSON.stringify(body ?? { detail: '測試沒有準備這支 API' }))
    }
    // 找不到的路徑一律給 index.html（和正式環境一樣，路由交給前端）
    const file = path.join(DIST, pathname)
    const found = file.startsWith(DIST) && existsSync(file) && path.extname(file) ? file : path.join(DIST, 'index.html')
    response.writeHead(200, { 'Content-Type': TYPES[path.extname(found)] ?? 'application/octet-stream' })
    response.end(readFileSync(found))
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  return { url: `http://127.0.0.1:${server.address().port}/`, close: () => server.close() }
}
