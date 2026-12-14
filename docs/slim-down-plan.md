# 架構瘦身計畫（2026-12-14）

狀態：**PR A（#29）、PR B（#31）與收尾文件（ADR-148–152、`docs/progress.md`）已完成**（2026-12-14 選 **1A、2C、3C、4C-1**）。軌道：一般功能（Gate 1–3）。

## 問題

本機實測（11/30–12/08）顯示系統每月花費約 **NT$1,155／月**（單是既有來源重抽約 NT$900／月、新候選抽取約 NT$147／月、發掘 agent 約 NT$86／月），把免費額度快速消耗殆盡。原因不是模型太貴（單次抽取約 NT$0.24），而是四個設計乘數疊加：

1. 302 個使用中來源全部每天（`daily`）爬一次，吵鬧網站半個月重抽 4–10 次。
2. 每次觸發重抽平均打 10–19 次 AI 呼叫（`extract` + `focus` + `retry` + `summary` + `verify` + `topics`）。
3. 30 天強制重抽安全網白花上限約 NT$310／月，加上背景常駐自動發掘與自動抽候選。
4. ADR-126 已決定淘汰的段落 `topics` AI 標記仍持續執行；且來源 `#151` 空白頁（0 chunks）在 `unchanged` 時誤報 `extracted`。

目標：在不犧牲資料正確性的前提下，先把月花費壓到 **NT$20–40／月**；原本 `docs/change-update-plan.md` 的段 2（AI 守門）先暫緩，段 4（更新鈴鐺）等瘦身完成再接上。

## 設計草圖

### 資料模型

- 本計畫（PR A 與 PR B）**不新增或修改任何資料庫結構**（不動 `chunks.topics` 與舊有 117 筆 `key != 'main'` 的獎學金資料）。

### 修改模組與介面

| 層 | 模組／檔案 | 變更內容 |
| --- | --- | --- |
| PR A（第一層） | `app/features/pipeline/due.py` | `frequency_for`：`active` 從 `"daily"` 改為 `"weekly"`（1A，修改 ADR-058） |
| PR A（第一層） | `app/features/pipeline/report.py` | `GONE_KINDS` 移除「對方憑證或加密設定有問題」（2C） |
| PR A（第一層） | `app/features/pipeline/jobs.py` | `due_source_ids` 停止排入 `pending_candidate_ids`；`discover_today` 只跑 `new_url`（2C）；修正 `summary == "unchanged"` 且 0 chunks 時誤報 `extracted` |
| PR A（第一層） | `app/features/scholarships/relevance.py`、`extract.py` | 拿掉 30 天強制重抽 `too_old`（12-06 2C，修改 ADR-079） |
| PR A（第一層） | `app/features/search/index.py` | `index_source` 停止呼叫 AI `label_topics`，新段落 `topics=[]`（ADR-126） |
| PR B（第二層） | `app/features/scholarships/extract.py` | `retry` 限首次抽取（`existing is None`）；重抽時若舊 `summary` 引用全在新版原文則沿用；停止 `focus` 另抽並改在詳情 API/UI 顯示 `other_scholarships`（3C、4C-1） |

### 邊界情況

- 未抽出獎學金的新來源與目錄頁（`frequency_for(None, ...)`）維持 `"daily"`，確保新加入來源與目錄解析正常運作。
- `discover_today` 若當日沒有符合 `new_url_targets` 的來源，直接回傳不呼叫 `discover()`。
- 空白頁來源（`summary == "unchanged"` 且 `has_chunks == False`）：嘗試建索引（空頁不呼叫 AI）並仍回報 `"unchanged"`。
- `topics-1` 提示詞檔案與 `index.TOPIC_VERSION`、`index.TOPIC_PROMPT` 暫保留，確保 `tests/test_prompts.py` 繼續驗證提示詞完整性。

### 範圍外

- 候選「先快篩再精抽」：背景發掘已關閉，留待未來手動擴充來源名單時再補。
- 刪除 `chunks.topics` 欄位與遷移、`prompts/topics/` 檔案。
- 段 2（AI 守門）與段 4（更新鈴鐺）：等 PR A、PR B 合併後再接續。

## 使用者決定（2026-12-14）

| 題號 | 選擇 | 說明 |
| --- | --- | --- |
| 1 | **1A** | 使用中來源改每週檢查 1 次（修改 ADR-058） |
| 2 | **2C** | 背景只留 `new_url`，關閉逐校找、搜尋補漏、自動抽候選；SSL 憑證錯移出 `GONE_KINDS`（修改 ADR-078／083） |
| 3 | **3C** | 自動 `retry` 只限首次抽取新來源時觸發（修改 ADR-111） |
| 4 | **4C-1** | 停止同頁 `focus` 另抽（修改 ADR-108），既有 117 筆原樣保留不再自動重抽；主獎學金詳細頁加「同頁其他獎學金」區塊顯示 `other_scholarships` 與官網連結 |
| 12-06 | **2C** | 拿掉 30 天強制重抽安全網（修改 ADR-079） |

## 要測的行為

| 行為 | 目標測試檔 |
| --- | --- |
| 使用中來源為 `weekly`，`None` 為 `daily` | `tests/test_pipeline_due.py` |
| SSL 憑證錯誤不計入 `site_gone` | `tests/test_pipeline_messages.py` |
| `due_source_ids` 不排入候選、`discover_today` 只跑 `new_url` | `tests/test_candidates_db.py`、`tests/test_slim_down.py` |
| 超過 30 天未抽但文字沒變時，不強制重抽 | `tests/test_relevance.py`、`tests/test_patch_db.py` |
| `index_source` 不呼叫 `label_topics`，新段落 `topics == []` | `tests/test_slim_down_db.py` |
| `summary == "unchanged"` 且 0 chunks 時回報 `unchanged` | `tests/test_slim_down.py` |
| 僅首次抽取會 `retry`，重抽不 `retry`（PR B） | `tests/test_retry_db.py` |
| 舊 `summary` 引用全在新版原文時沿用、不重寫（PR B） | `tests/test_slim_down_db.py` |
| 不再跑 `focus` 另抽，詳情 API 與頁面顯示 `other_scholarships`（PR B） | `tests/test_multi_scholarship_db.py` |

## 清單

每一項做完，把指令的真實輸出貼在下面才打勾。

### PR A：第一層止血

- [x] 使用中來源改為每週檢查一次（1A） -> verify: `cd backend && uv run pytest tests/test_pipeline_due.py`

  ```
  8 passed in 0.02s
  ```

- [x] SSL 憑證錯誤不計入 `site_gone`（2C） -> verify: `cd backend && uv run pytest tests/test_pipeline_messages.py -k missing_homepages`

  ```
  1 passed, 15 deselected in 0.03s
  ```

- [x] 背景發掘只留 `new_url` 且不再自動排入候選（2C） -> verify: `cd backend && uv run pytest tests/test_candidates_db.py` / `tests/test_slim_down.py -k discover_today`

  ```
  10 passed in 2.38s
  1 passed, 1 deselected in 0.89s
  ```

- [x] 拿掉 30 天強制重抽安全網（12-06 2C） -> verify: `cd backend && uv run pytest tests/test_relevance.py tests/test_patch_db.py`

  ```
  5 passed in 0.93s
  ```

- [x] `index_source` 停止呼叫 AI `label_topics`（ADR-126） -> verify: `cd backend && uv run pytest tests/test_slim_down_db.py tests/test_prompts.py`

  ```
  16 passed in 0.91s
  ```

- [x] 空白頁 0 chunks 且 `unchanged` 時回報 `unchanged`（修 `#151`） -> verify: `cd backend && uv run pytest tests/test_slim_down.py -k zero_chunks`

  ```
  1 passed, 1 deselected in 0.87s
  ```

- [x] PR A 後端完整檢查 -> verify: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`

  ```
  493 passed, 1 warning in 18.22s
  All checks passed!
  Success: no issues found in 128 source files
  ```

### PR B：第二層降乘數（PR A 合併後開新 worktree）

- [x] `retry` 只限首次抽取新來源（3C） -> verify: `cd backend && uv run pytest tests/test_retry_db.py`

  ```
  6 passed in 0.60s
  ```

- [x] 重抽時舊 `summary` 引用全在新版原文就沿用 -> verify: `cd backend && uv run pytest tests/test_slim_down_db.py -k reuse_summary`

  ```
  1 passed, 1 deselected in 0.47s
  ```

- [x] 停止 `focus` 另抽，詳情 API 回傳 `other_scholarships`（4C-1） -> verify: `cd backend && uv run pytest tests/test_multi_scholarship_db.py`

  ```
  8 passed in 0.68s
  ```

- [x] 詳細頁新增「同頁其他獎學金」區塊、前端型別重產與建置、附 UI 截圖 -> verify: `cd frontend && npm run gen:api && npm run build`

  ```
  openapi.json → src/api/schema.d.ts [44.7ms]
  ✓ built in 449ms
  截圖（#31）：/Users/joe/Develop/scholarship-agent/.screenshots/pr-31/（desktop 與 mobile 各 1 張）
  ```
- [x] PR B 完整檢查 -> verify: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`

  ```
  495 passed, 1 warning in 7.57s
  All checks passed!
  Success: no issues found in 128 source files
  ```

### 收尾

- [x] 依新 `AGENTS.md` 取消獨立學習卡並清理未使用的 `docs/learning/` -> verify: `test ! -d docs/learning && ! grep -n "docs/learning" README.md`

  ```
  docs/learning 已移除（5 份舊檔案）；README.md 連結已移除
  ```

- [x] 將 1A、2C、3C、4C-1、12-06 2C 追加為 ADR（ADR-148–152）至 `docs/adr.md` -> verify: `grep -n "^### ADR-14[89]\|^### ADR-15[012]" docs/adr.md`

  ```
  722:### ADR-148 使用中來源改為每週檢查一次...
  727:### ADR-149 背景發掘只保留壞掉來源找新網址...
  732:### ADR-150 拿掉每 30 天強制整份重抽安全網...
  737:### ADR-151 自動重試 retry 僅限新來源首次抽取...
  742:### ADR-152 停止同頁其他獎學金 focus 另抽...
  ```

- [x] 更新 `docs/progress.md` -> verify: `grep -n "PR #31" docs/progress.md`

  ```
  79:- 架構瘦身第二層（2026-12-14，issue #30，PR #31 已合併，ADR-151–152）...
  ```

- [ ] Google AI Studio 上限恢復後實測 7 天，對照每日花費 -> verify: `cd backend && uv run python -m app.features.costs`

## Claude 自行決定

1. 計畫檔放 `docs/slim-down-plan.md`，照專案各計畫檔的命名慣例。
2. `due.frequency_for(None, ...)` 維持 `"daily"`，讓目錄頁與尚未抽出獎學金的新來源行為不變。
3. `relevance.decide` 保留選填參數 `last_extracted` 與 `now`（預設 `None`），避免現有呼叫端需同時大改簽章。
4. `search/index.py` 保留 `TOPIC_VERSION`、`TOPIC_PROMPT` 與 `label_topics` 定義不刪，讓 `tests/test_prompts.py` 的提示詞完整性檢查持續有效；待未來清理資料庫 `chunks.topics` 時一併移除。
5. `jobs.discover_today` 當日沒有 `new_url_targets` 時直接早退回傳 `"沒有需要找新網址的來源"`，不觸發 `discover()`。
