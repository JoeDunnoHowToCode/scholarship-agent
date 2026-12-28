// 前端的歐洲國碼（src/lib/regions.ts）要和後端 discovery/candidates.py 的 EUROPE 一致（issue #187）。
// 放在 scripts/ 是因為要讀 frontend/ 外面的檔案，Vitest 不允許。
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { test } from 'node:test'

import { EUROPE } from '../src/lib/regions.ts'

test('歐洲的國碼和後端一致（英國在前端另外算）', () => {
  const candidates = readFileSync(path.resolve(import.meta.dirname, '../../backend/app/features/discovery/candidates.py'), 'utf8')
  const block = candidates.match(/^EUROPE = frozenset\(\{([\s\S]*?)^\}\)/m)?.[1] ?? ''
  const backend = [...block.matchAll(/"([A-Z]{2})"/g)].map((found) => found[1])
  assert.ok(backend.includes('GB'), '讀不到後端的國碼')
  assert.deepEqual([...EUROPE, 'GB'].sort(), backend.sort())
})
