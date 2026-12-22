# 計畫：名額類別的「待確認」——重算學位檢查、內部代號改中文、訪客不顯示

> 使用者 2026-12-21 選 C：「修錯加上訪客不顯示，先給我計畫」。核准原話（2026-12-22）：「名額類別計畫可以」

## 1. 要解決的問題

有多個名額類別的獎學金（例如 id 7：一般名額 15、NDICI 名額 5），詳細頁「名額類別」區塊每一類下面會顯示「待確認：…」。訪客可見的有 22 頁：

| 訪客看到的 | 頁數 |
| --- | --- |
| 官網原文找不到這個類別名稱 | 15 |
| 官網原文沒寫到「碩士／學士」，可能不能讀 | 9 |
| name_too_long（內部代號沒翻成中文） | 5 |
| 官網沒寫這個名額數字 | 2 |

## 2. 原因

1. 每一類的檢查結果在抽取時算好，存在 `extracted["verification"]["categories"]`（`{類別名稱: [問題代號]}`），由 `backend/app/features/scholarships/verify.py` 的 `category_issues` 產生。
2. #121 改了學位規則（`rules.degree_supported`），也重算了整個獎學金的 `verification["degrees"]`，但沒有重算每一類的 `degree_not_in_quote:<學位>`，所以這裡還是舊規則的結果。
3. `frontend/src/lib/labels.ts` 的 `ISSUE_NAMES` 少了 `name_too_long`，`nameOf` 找不到就原樣顯示代號。
4. 詳細頁 API（`api.py` `read_scholarship`，約 598 行）對訪客和工作台回傳一樣的 `issues`。

## 3. 設計（要改的東西）

| # | 改什麼 | 改哪裡 | 改之前 | 改之後 |
| --- | --- | --- | --- | --- |
| 1 | 每一類的學位檢查抽成一個公開函式，抽取時和重算時共用 | `verify.py`：新函式（例如 `category_degree_issues(category, draft_degrees_evidence, multiple)`），`category_issues` 改呼叫它 | 學位檢查寫在 `category_issues` 迴圈裡 | 行為不變，只是抽出來；避免重算程式自己再寫一份而跟抽取時不一致 |
| 2 | 重算程式也重算每一類的學位檢查 | `backend/scripts/recheck_degrees.py` | 只重算 `verification["degrees"]` | 另外對每一類：拿掉舊的 `degree_not_in_quote:*`，用第 1 條的函式重算後放回；`name_*`、`quota_*` 不動（那兩種要原文快照，這次規則沒變）；某類沒有任何問題就從字典拿掉；JSONB 整個重新指定 |
| 3 | 重算的防呆照 #121 | 同上 | — | 預設 `--dry-run` 只出報告；某一類「多出」新的學位問題就算倒退、結束碼 1、拒絕寫入；`--apply` 先把舊的 `verification["categories"]` 一起備份；`--restore` 兩個都還原 |
| 4 | `name_too_long` 改成中文 | `labels.ts` `ISSUE_NAMES` | 顯示「name_too_long」 | 「類別名稱太長，可能把資格說明當成了名稱，請看原文」（只在工作台看得到） |
| 5 | 訪客看不到類別的「待確認」 | `api.py` `read_scholarship` | 訪客和工作台都回傳 `issues` | 訪客 `issues` 一律回傳空清單；工作台照舊。前端已經是「空清單就不畫」，不用改 |

### 邊界情況

- 只有一個類別：照抽取時的規則，學位證據可以用整個獎學金的 `degrees_evidence`（ADR-046）；這種頁面前端本來就不畫「名額類別」區塊。
- 類別名稱重複或在 `verification["categories"]` 找不到：照舊當作沒有問題。
- 很早期沒有 `verification` 的資料：跳過。

### 預估結果（唯讀原型，對目前 DB 全部資料）

| 項目 | 數字 |
| --- | --- |
| 類別的學位警告總數 | 527 |
| 用新規則重算後消失 | 160（影響 148 筆獎學金） |
| 新增的警告（倒退） | 0 |
| 訪客可見的 22 頁 | 改完後 0 頁顯示「待確認」 |

## 4. 改錯怎麼辦

1. 第 1 條是純抽出：先跑完整測試貼結果，抽完再跑一次，結果要一樣。
2. 重算程式的新測試：會消失的例子、不能消失的反例、倒退就拒絕寫入、備份與還原，例子取自真實證據句。
3. PR 附 `--dry-run` 報告（id／類別名稱／改之前／改之後／證據句），可以逐筆看。
4. 正式寫入等 PR 合併後由規劃 chat 在 main checkout 跑，先備份；改錯就 `--restore` 再 `git revert`。
5. 不改學位、證據句、類別名稱，不刪資料，沒有 migration，不呼叫 AI。

## 5. 不做的事

- 「官網原文找不到這個類別名稱」15 頁、「名額數字」2 頁的根本原因（AI 自己取名稱、原文沒寫數字）：這次只對訪客隱藏，工作台照舊顯示；要修根本原因另外寫計畫。
- 「AI 讀的結果和官網原文對不上」143 頁：另外的計畫。
- 「同一個網頁還提到這些獎學金」區塊（分類重整計畫 PR4 會改）。
- 不改名額類別區塊的版面。

## 6. 測試對象

| 行為 | 測試檔 |
| --- | --- |
| 抽出的學位函式行為和原本一樣、新規則下入學條件句能通過 | `backend/tests/test_verify.py` |
| 重算程式：類別學位重算、倒退拒絕、備份還原 | `backend/tests/test_recheck_degrees.py` |
| 訪客的類別 `issues` 是空的、工作台照舊 | `backend/tests/test_detail_degrees_db.py` |
| `name_too_long` 顯示中文 | `frontend` 的 `npm test`（labels 單元測試） |

## 7. 檢查清單

- [x] 抽出前完整測試結果 -> verify: `cd backend && uv run pytest -q`
  ```
  593 passed, 2 warnings in 12.77s
  ```
- [x] 抽出每一類的學位檢查函式，`category_issues` 結果不變；入學條件句在類別也算碩士 -> verify: `cd backend && uv run pytest tests/test_verify.py -q`
  ```
  紅燈：1 failed, 11 passed（module 'verify' has no attribute 'category_degree_issues'）
  綠燈：12 passed in 0.09s
  ```
- [x] 重算程式重算類別的學位警告，`name_*`、`quota_*` 不動，沒問題的類別從字典拿掉 -> verify: `cd backend && uv run pytest tests/test_recheck_degrees.py -q`
  ```
  紅燈：1 failed, 3 passed（報告裡沒有 Great Scholarship 那一行）
  綠燈：4 passed in 0.09s
  ```
- [x] 類別多出新的學位警告就算倒退、拒絕寫入；`--apply` 先備份類別結果，`--restore` 還原 -> verify: `cd backend && uv run pytest tests/test_recheck_degrees.py -q`
  ```
  紅燈：3 failed, 3 passed（倒退時結束碼是 0；備份檔裡沒有 categories）
  綠燈：6 passed in 0.08s
  ```
- [x] 訪客的類別 `issues` 是空清單，工作台照舊 -> verify: `cd backend && uv run pytest tests/test_detail_degrees_db.py -q`
  ```
  紅燈：1 failed, 2 passed（訪客拿到 ['name_too_long', 'degree_not_in_quote:master']）
  綠燈：3 passed in 0.14s
  ```
- [x] `name_too_long` 顯示「類別名稱太長，可能把資格說明當成了名稱，請看原文」 -> verify: `cd frontend && npm test`
  ```
  紅燈：1 failed（expected 'name_too_long' to be '類別名稱太長，可能把資格說明當成了名稱，請看原文'）
  綠燈：Tests 1 passed (1)；完整 npm test 見最後一項
  ```
- [x] 對目前 DB 跑 `--dry-run`，報告附在 PR：類別警告消失約 160 個、0 倒退 -> verify: `cd backend && uv run python scripts/recheck_degrees.py --dry-run`
  ```
  變成 supported 0 筆；倒退 0 筆
  類別警告有變的 152 類（148 筆獎學金）；倒退 0 類
  只出報告（--dry-run）；要寫入請加 --apply
  （另外統計：類別學位警告 527 → 367，消失 160；一類可能同時有好幾個學位警告，所以是 152 類、160 個）
  ```
- [x] 全部檢查通過 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm ci && npm run build && npm test && npm run test:scripts`
  ```
  598 passed, 2 warnings in 24.13s
  All checks passed!
  Success: no issues found in 145 source files
  ✓ built in 397ms
  Test Files  13 passed (13) / Tests  68 passed (68)
  ℹ tests 77 / ℹ pass 77 / ℹ fail 0
  ```

## 8. Agent 自行決定與實作發現

1. `tests/test_unreachable_db.py::test_three_failed_days_on_the_real_database` 任務說明寫本機會失敗，2026-12-22 在本機實際是通過的（基準線 593 passed、0 失敗）。
2. 備份檔格式：一筆現在可能同時改 `degrees` 與 `categories`，所以備份的值從字串 `"degree_not_in_quote"` 改成「改之前的欄位」，例如 `{"degrees": "degree_not_in_quote", "categories": {…}}`，只放有改的欄位。因此 `test_apply_backs_up_first_and_restore_undoes_it` 裡「備份檔內容」那一行斷言要跟著改（檢查沒有變鬆，還是逐字比對整個檔）。`--restore` 仍然看得懂 #121 的舊備份（main checkout 有一份 118 筆的）。
3. 同一筆裡有兩個同名類別時（`verification["categories"]` 以名稱當鍵，分不出是哪一個），兩個的學位問題合併計算：寧可多報、因倒退而拒絕寫入，也不要漏掉警告。
4. 只有一個類別時，判斷會借用整個獎學金的證據句（ADR-046）。逐筆看報告時發現有 7 類的警告消失、但印出的證據句看不出原因（2432、2462、3826、4508、6164、6177、6179），查證後判斷正確，是報告漏印借用的句子；補測試與修正（紅燈 1 failed, 6 passed；綠燈 7 passed）。
