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
| 2 | 認得碩士的其他寫法 | `rules.py` `DEGREE_KEYWORDS["master"]` | 只認 master、MSc、MA、MBA、LLM、碩士 | 加上 `LL.M.`、`EMJM`／`EMJMD`、`Erasmus Mundus joint (master's) degree`、`postgraduate taught`／`taught postgraduate`／`PGT`、單獨的 `postgraduate`（後面接 research 的不算）；博士加上 `postgraduate research`／`PGR`（2026-12-21 使用者選 B 補上） |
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
| 警告消失（第 1～3 條） | 26（補規則前 24） |
| 只顯示有證據的學位（第 5 條） | 1（補規則前 3） |
| 證據句沒提學位，照樣顯示不提示（第 8 條） | 20（補規則前 22） |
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
- 驗證 PR #121 時發現第 5 條讓 5683（Undergraduate and Postgraduate）少了碩士、5670（Postgraduate research and Postgraduate taught）少了博士：**「B，合併前補規則」**（2026-12-21）——碩士認單獨的 postgraduate（後面接 research 的不算），博士認 postgraduate research／PGR。

## 8. 檢查清單

- [x] 隱形連字號拿掉後能認出 master -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
  ```
  12 passed in 0.15s
  ```
- [x] LL.M.、EMJMD、Erasmus Mundus joint degree、postgraduate taught 算碩士；學士班獎學金的句子不算 -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
  ```
  13 passed in 0.04s
  ```
- [x] 「要先有學士」的入學條件句算碩士，但不算博士、不算學士 -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
  ```
  14 passed in 0.04s
  ```
- [x] verify 對 EDISS 這類證據句的學位狀態變成 supported -> verify: `cd backend && uv run pytest tests/test_verify.py -q`
  ```
  11 passed in 0.06s
  （用修正前的 rules.py 跑：1 failed, 10 passed —— 見第 9 節第 1 點）
  ```
- [x] 重算程式預設只出報告、原本通過的不倒退、`--apply` 先備份、`--restore` 可還原 -> verify: `cd backend && uv run pytest tests/test_recheck_degrees.py -q`
  ```
  3 passed in 0.10s
  ```
- [x] 訪客只看到有證據的學位，工作台看到全部 -> verify: `cd backend && uv run pytest -q -k detail`（實際跑 `uv run pytest tests/test_detail_degrees_db.py -q`）
  ```
  1 passed, 1 warning in 0.20s
  ```
- [x] 證據句沒提學位時，訪客看到學位且不掛提示；工作台仍有警告 -> verify: 同上
  ```
  2 passed, 1 warning in 0.20s
  ```
- [x] 訪客看不到年份推算的提示，工作台和 Telegram 照舊 -> verify: `cd backend && uv run pytest tests/test_detail_year_inferred_db.py tests/test_notification_rules.py tests/test_detail_summary_db.py -q`
  ```
  12 passed, 1 warning in 1.02s
  ```
- [x] 訪客看不到「申請方式不確定」那一列，工作台照舊 -> verify: `cd frontend && node --test scripts/how-to-apply.test.mjs`
  ```
  ℹ pass 2
  ℹ fail 0
  ```
- [x] 對目前 DB 跑 `--dry-run`，報告附在 PR：24／3／22、0 倒退 -> verify: `cd backend && uv run python scripts/recheck_degrees.py --dry-run`
  ```
  變成 supported 118 筆；倒退 0 筆
  只出報告（--dry-run）；要寫入請加 --apply
  只看訪客可見的 322 筆（details.json 的 id）：supported/all 28、degree_not_in_quote/partial 1（114）、degree_not_in_quote/none 20
  （補 postgraduate 規則前是 24／3／22；預期的 26 少算了 5608、5609 這 2 筆 none → all，見第 9 節第 9 點）
  ```
- [x] 「Postgraduate research／PGR」算博士；單獨的「Postgraduate」算碩士，「Postgraduate research」不算碩士 -> verify: `cd backend && uv run pytest tests/test_rules.py -q`
  ```
  紅燈：1 failed, 14 passed（degree_supported('phd', ['Qualification level\nPostgraduate research and Postgraduate taught']) 是 False）
  綠燈：15 passed in 0.05s
  ```
- [x] 全部檢查通過 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm ci && npm run build && npm test && npm run test:scripts`
  ```
  1 failed, 558 passed, 2 warnings  ← test_unreachable_db 的既有失敗，見第 9 節第 4 點
  All checks passed!
  Success: no issues found in 140 source files
  ✓ built in 754ms
  Test Files  12 passed (12) / Tests  64 passed (64)
  ℹ tests 70 / ℹ pass 70 / ℹ fail 0
  ```

## 9. Agent 自行決定與實作發現

1. 清單第 4 項（verify 整體）的行為由第 3 項的規則帶出，測試寫好就通過、沒有紅燈；改用「換回修正前的 rules.py 會失敗」證明測試有效，以一般 `test:` commit 收錄。
2. 重算程式只重跑程式規則那一關：規則通過就記 `supported`，不重跑「引用在原文」與 AI 兩關（計畫禁止呼叫 AI）。只重算 `supported` 與 `degree_not_in_quote` 兩種狀態，其他狀態不是學位規則決定的，不動。
3. `other` 沒有關鍵字規則（一律通過），不算「證據句有提到學位」；否則 [master, other] 這種列會被判成「部分支持」而只剩 other。部分支持的列，訪客看到被支持的學位加上 other。
4. `tests/test_unreachable_db.py::test_three_failed_days_on_the_real_database` 在換回 base 版程式後一樣失敗：是跟真實資料庫內容有關的既有問題，不在本任務範圍。
5. DB 全部列的數字（68／82／135）比計畫多，是因為 DB 還有封存、重複等訪客看不到的列；只看訪客可見的 322 筆就是 24／3／22、0 倒退，和預估一致。
6. 「要先有學士」規則也讓 id 5653（「hold a conditional offer for an undergraduate or postgraduate degree course」）的碩士變成有證據；原文有 postgraduate，結果正確。
7. 訪客隱藏「申請方式不確定」時，重點區的「怎麼申請」與資格區的「申請方式」兩列都不顯示（同一個判斷）。
8. 類別（categories）裡的 `degree_not_in_quote:<學位>` 提示不在計畫範圍，照舊。
9. 補 postgraduate 規則後，訪客可見列變成 supported 的是 28 不是預期的 26：除了 5683、5670（部分 → 全部），5608「Home Postgraduate Part Fee Scholarship」、5609「Postgraduate Sanctuary Scholarship」也從「沒提學位」變成「全部」，所以是 24 + 4 = 28；部分 1、沒提學位 20 與預期相同。
10. 重算程式不寫變更紀錄（Gemini 審查第二輪要求寫）：變更紀錄只記 `changes.IMPORTANT_FIELDS`，`verification` 不在裡面，學位清單本身也不改；「覆寫與變更紀錄同一交易」適用於有變更紀錄的欄位。和 `extract.recheck_rules`／`recheck_amounts` 一樣，只在程式裡加註解說明。
