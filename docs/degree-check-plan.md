# 計畫：修正「學位可能不能讀」的錯誤警告，以及兩句不需要給訪客看的提示

> 使用者 2026-12-21 核准：「A，可以做了」（第 7 節選 A）。

## 1. 要解決的問題

有 49 頁顯示「官網原文沒寫到這個學位，可能不能讀」，其中很多是碩士學程被說成「碩士可能不能讀」，這是錯的。另外兩句提示（年份是推算的、申請方式不確定）對訪客沒有幫助。

## 2. 現在的檢查怎麼運作

1. AI 讀官網，填「學位＝碩士」，並附一句原文當證據（`extracted["degrees_evidence"]`）。
2. 程式檢查證據句裡有沒有 master、MSc、碩士等字（`backend/app/features/scholarships/rules.py` 的 `DEGREE_KEYWORDS`、`degree_supported`）。
3. 沒有的話，`verify.py` 的 `rule_status` 把 `verification["degrees"]` 記成 `degree_not_in_quote`，詳細頁顯示警告（`frontend/src/lib/labels.ts` 的 `verificationNote`）。

例子（EDISS，id 3819）：證據句「A Bachelor's or equivalent undergraduate degree (at least 180 ECTS)…」沒有 master，所以掛了警告；但這正是碩士班的入學條件。

## 3. 設計（要改的東西）

| # | 改什麼 | 改哪裡 | 改之前 | 改之後 |
| --- | --- | --- | --- | --- |
| 1 | 比對前先拿掉隱形連字號 U+00AD | `rules.py` `degree_supported` | 「Euro­pean Mas­ter」認不出 master | 先移除 U+00AD 再比對 |
| 2 | 認得碩士的其他寫法 | `rules.py` `DEGREE_KEYWORDS["master"]` | 只認 master、MSc、MA、MBA、LLM、碩士 | 加上 `LL.M.`、`EMJM`／`EMJMD`、`Erasmus Mundus joint (master's) degree`、`postgraduate taught`／`taught postgraduate`／`PGT` |
| 3 | 「要先有學士」的入學條件句算碩士的證據（只用在碩士，不算博士、不算學士） | `rules.py` 新規則 | 句子只提到 Bachelor 就判碩士沒證據 | 「hold／obtain／complete … bachelor／undergraduate／first-cycle degree」「bachelor … degree … required／equivalent／ECTS」「minimum／at least … bachelor」這類入學條件句，算碩士的證據 |
| 4 | 已存的檢查結果重算 | 新增一次性程式（`backend/scripts/` 下） | DB 記著舊結果 | 用存好的 `degrees_evidence` 與新規則重算 `verification["degrees"]`；不呼叫 AI；學位與證據句不改、不刪資料 |
| 5 | AI 多填的學位，訪客只看到有證據的那些 | `api.py` 詳細頁回傳（約 603 行） | 碩士學程被多標博士時整欄掛警告 | 訪客：證據句至少支持一個學位時，只回傳被支持的學位，且不掛警告；工作台照舊看到全部與警告 |
| 6 | 訪客看不到「官網沒寫年份，年份是推算的」 | `score.py` `describe_cycle` 與 `api.py` 呼叫處（366、496、575 行） | 訪客與工作台都顯示 | 只有工作台顯示；Telegram（`notifications/generate.py`）照舊 |
| 7 | 訪客看不到「AI 讀不出確定的申請方式」 | `ScholarshipDetail.tsx` `howToApply`（約 600 行，兩處呼叫） | 99 頁顯示，同頁兩次 | 申請方式為 `unclear` 且檢查沒過時，訪客那一列不顯示；工作台照舊 |
| 8 | 證據句沒提學位的列（第 7 節選 A） | `api.py` 或前端 | 掛「可能不能讀」警告 | 訪客照樣顯示學位、不掛提示；工作台照舊顯示警告 |

### 邊界情況

- 學位是 `other`：沒有比對規則，照舊一律通過。
- 證據句是空的：照舊。
- 一列 [master, phd]，證據只支持 master → 訪客只看到碩士（第 5 條）。
- 一列 [master, phd]，證據完全沒提學位 → 訪客看到兩個都顯示、不掛提示（第 8 條，選 A）。
- 「Bachelor programmes: €2,000 scholarship」這種講學士班獎學金的句子，不能被第 3 條當成碩士證據。

### 預估結果（用 `details.json` 原型跑過）

| 結果 | 頁數 |
| --- | --- |
| 警告消失（第 1～3 條） | 24 |
| 只顯示有證據的學位（第 5 條） | 3 |
| 證據句沒提學位，照樣顯示不提示（第 8 條） | 22 |
| 原本通過、改後變不通過 | 0（共 251 筆原本通過） |

## 4. 改錯怎麼辦

1. 每條新規則都有「應該通過」和「不應該通過」的測試，例子取自真實資料。
2. 重算程式先只出報告（`--dry-run`，預設）：列出每筆「id／改之前／改之後／證據句」，附在 PR；原本通過的列一筆都不能變成不通過，否則程式結束碼非 0。
3. 真的寫入（`--apply`）前，先把要改的列的舊 `verification["degrees"]` 存成 JSON 備份檔；另有 `--restore <備份檔>` 還原。
4. 真的寫入等 PR 合併後才在 main checkout 跑（由規劃 chat 執行），不在 worktree 裡改正式資料。
5. 學位、證據句都不改不刪；要退回就 `git revert` 再跑 `--restore`。
6. JSONB 欄位整個重新指定（專案規範），寫入與變更紀錄同一交易（若此欄位有變更紀錄）。

## 5. 不做的事

- 「AI 讀的結果和官網原文對不上」那 143 頁：另外追原因，另外寫計畫。
- 詳細頁其他清理（×1、沒資料的欄位不顯示、原文收合、「同一個網頁還提到這些獎學金」）：另外的計畫。
- 搜尋／學位篩選仍用完整的學位陣列；AI 多填博士的那 3 筆搜「博士」仍會出現。
- 不改提示詞、不重新抽取、不新增資料表或欄位（沒有 migration）。

## 6. 測試對象

| 行為 | 測試檔 |
| --- | --- |
| 第 1～3 條規則 | `backend/tests/test_rules.py`（`degree_supported` 公開函式） |
| `verify` 整體狀態不再誤判 | `backend/tests/test_verify.py` |
| 重算程式：報告、不倒退、備份、還原 | 新測試檔 `backend/tests/test_recheck_degrees.py`（用測試 DB） |
| 訪客／工作台的學位與警告（第 5、8 條） | 詳細頁 API 測試（現有的 scholarships API 測試檔） |
| 年份推算提示只給工作台（第 6 條） | API 測試；`test_notifications`（Telegram 照舊） |
| 申請方式不確定那列訪客不顯示（第 7 條） | `frontend` 的 `npm run test:scripts`（真 Chrome） |

## 7. 使用者的選擇

- 證據句沒提學位的 22 頁：**A 照樣顯示，不提示**（2026-12-21）。

## 8. 檢查清單

- [ ] 隱形連字號拿掉後能認出 master -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
- [ ] LL.M.、EMJMD、Erasmus Mundus joint degree、postgraduate taught 算碩士；學士班獎學金的句子不算 -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
- [ ] 「要先有學士」的入學條件句算碩士，但不算博士、不算學士 -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
- [ ] verify 對 EDISS 這類證據句的學位狀態變成 supported -> verify: `cd backend && uv run pytest tests/test_verify.py -q`
- [ ] 重算程式預設只出報告、原本通過的不倒退、`--apply` 先備份、`--restore` 可還原 -> verify: `cd backend && uv run pytest tests/test_recheck_degrees.py -q`
- [ ] 訪客只看到有證據的學位，工作台看到全部 -> verify: `cd backend && uv run pytest -q -k detail`
- [ ] 證據句沒提學位時，訪客看到學位且不掛提示；工作台仍有警告 -> verify: `cd backend && uv run pytest -q -k detail`
- [ ] 訪客看不到年份推算的提示，工作台和 Telegram 照舊 -> verify: `cd backend && uv run pytest -q`
- [ ] 訪客看不到「申請方式不確定」那一列，工作台照舊 -> verify: `cd frontend && npm run test:scripts`
- [ ] 對目前 DB 跑 `--dry-run`，報告附在 PR：24／3／22、0 倒退 -> verify: `cd backend && uv run python scripts/<重算程式>.py --dry-run`
- [ ] 全部檢查通過 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm ci && npm run build && npm test && npm run test:scripts`
