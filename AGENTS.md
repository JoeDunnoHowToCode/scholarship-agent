# 留學獎學金 Agent（專案規則）

自動收集歐洲留學獎學金，依使用者條件評分並說明理由，用 Telegram 通知，在網頁列出獎學金與所需文件。公開唯讀網站（https://nomoneyfly.vercel.app ，站名「沒錢也要飛」）已上線，每日檢查、個人資料與工作台留在 Mac 本機（上雲見 ADR-162、170）。

## 目標與限制

| 主題 | 決定 | ADR |
| --- | --- | --- |
| 品質屬性 | 盡快做出能用的版本、學習價值與作品集、結果準確可信 | 001 |
| 限制 | 每月 AI 費用上限 NT$7,000；不送可識別個人的資料到雲端（目前僅同步公開唯讀資料，完整上雲時再依 ADR-162、170 調整） | 001、012、013、049、162、170 |

## 專案協作約定

- 實作前先讀 `docs/adr.md` 的「已決定」；遇新架構選擇依 `docs/decision-format.md` 說明，使用者選定後追加成 ADR；若選擇與品質屬性或既有 ADR 衝突須指出後果（架構審查）。
- 程式碼附初學者看得懂的簡短註解；每完成一個階段更新 `docs/progress.md`。
- 不寫目前無法測試的程式；不要要求使用者把 API 金鑰貼進對話（請自行寫入 `backend/.env`）。
- 需要我選擇時，一律用 A、B、C 選項列出，每項寫一句說明與代價，讓我回一個字母就能決定。

## 專案 Issue 與 PR 細則（詳見 `docs/agent-workflow-plan.md`）

- **Issue**（`.github/ISSUE_TEMPLATE/task.md`）：核准計畫產生的標 `from-plan`；agent 自發發現的標 `needs-approval`，先在對話問我；我同意後，把我的原話記在 issue、標籤換成 `from-plan` 才動工（我沒同意前禁止動工或換標籤）。門檻項寫「需要核准的項目」，檢查異動寫「檢查變更」。
- **PR**（`.github/pull_request_template.md`）：在目前 worktree 的分支上開發 → 開 draft PR（含 `Closes #N`；issue 沒寫的事列在「## 計畫外的改動」並附我同意的原句，沒有寫「無」，R7 把關）→ CI 全綠後 `gh pr ready`；審查接在測試之後自動跑（ADR-160，準則見 `.github/REVIEW_RULES.md`）：draft 不審、測試沒過不審、ready 且測試通過才審，之後每推一次且測試通過就重審一次 → 審查失敗就修正後直接推；要連推多個 commit 時先 `gh pr ready --undo`，推完再 `gh pr ready`，只審一次。
- **PR 標題與 Commit**：PR 標題一律使用「`<英文type>: <繁體中文說明>`」（可選 `(<scope>)`，例如 `feat: 新增更新鈴鐺`），由 `scripts/pr_policy.py` R6 把關；分支內的 commit 訊息也用同一格式：英文 type 前綴＋繁體中文說明（例如 `test: 更新鈴鐺顯示未讀數 (red)`、`feat: 新增更新鈴鐺`），程式識別字與檔名保留英文。
- **UI 變更**（`frontend/src/pages`、`components`、`.css`）：依改動分級截圖（ADR-172）——1) **元件小改**：`--selector <CSS> --pad 24 --theme light`（1–2 張局部圖，預設不拍深色，深色漏寫變數靠測試或手動檢查）；2) **區塊／互動狀態**：`--mode viewport --theme light`（1–2 張視窗圖）；3) **整頁／版面／配色／主題**：不加篩選參數拍 4 張（桌機與手機 × 淺深雙色，整頁）。依序 1) 啟動網頁後跑 `cd frontend && node scripts/screenshot.mjs --pr <PR編號> [分級參數] <網址>`，截圖存主目錄 `.screenshots/pr-<PR編號>/`；2) 跑 `cd frontend && node scripts/screenshot-gallery.mjs --pr <PR編號>` 產生 Orca 內嵌對照頁；3) 回覆內附上它印出的 `::orca-visual{...}` 那幾行；4) 在 PR 的「## 截圖」照固定三欄位填寫（`在哪裡看`、`檔案位置`、`內容`，並在`內容`標明對應哪一級截圖）。**非 Orca 環境備援**：沒有 `ORCA_CHAT_SCRATCH_DIR` 時無法產生對照頁，改在對話直接貼重點截圖（1–4 張），PR 的「## 截圖」仍照相同三欄位寫，`在哪裡看` 寫明「對話貼圖」。

## Worktree 規範

- 一個任務＝一個 worktree＝一個分支＝一個 PR＝自己的 chat。
- 我要求開工時，用 `orca worktree create --name <任務名稱> --agent <目前的 agent> --prompt "<完整任務說明>"` 開 worktree 並交給裡面的新 chat；`--agent` 跟著 main chat 目前所屬的 agent：Claude Code→`claude`、Antigravity→`antigravity`、Codex→`codex`。不要用 `git worktree add`，也不要從 main checkout 跨目錄開發。
- 小任務試行交給免費工具（`--agent freebuff` 或 `opencode2`）：只限文件、介面文字、不改資料結構的小修正。碰到資料庫與遷移、提示詞、個人資料或 `.env`、花錢、CI 與規則檢查的，一律留給目前的 agent。它們讀不到我的全域規則，所以交接說明要寫齊：改哪些檔、不能碰什麼、驗證指令、commit 用繁中、不能合併 PR。開之前用一句話告訴我交給誰、為什麼。
- 開 worktree 時預設不指定模型；只有任務明顯很簡單或特別困難時，先列出模型選項與理由讓我選，我沒選之前不要開；列出的模型 id 要用該 agent 那家的。
- 開 PR 後，用 `orca worktree set --worktree active --display-name "#<PR編號> <任務名稱>"` 把 PR 編號加到 worktree 名稱最前面。
- main checkout 固定停在 `main`（背景 worker 直接跑這裡的程式），只做規劃、查資料與清理。
- 若需開新功能分支，僅在當前 worktree 內作業；PR 合併後提醒我刪除該 worktree 並執行 `git worktree prune`。

## 程式規範

- 目錄：`backend/app/features/<功能>/` 放路由、邏輯與資料表；`backend/app/core/{llm,notify,fetch,storage}/` 放介面與轉接頭；`backend/app/shared/` 放 db 與 settings。
- 每個資料表另有 API 用 Pydantic 模型，API 不直接回傳 ORM 物件。
- 存取個人資料的函式一律將 `user_id` 設為必要參數。
- 覆寫獎學金資料與寫入變更紀錄必須在同一個交易內。
- JSONB 欄位須整個重新指定，不可原地修改字典（否則 SQLAlchemy 偵測不到變更）。
- 列表查詢關聯資料一律使用 `selectinload`，避免 N+1 查詢。
- 抽取用 Pydantic schema：可能缺的欄位允許 `null` 或 `unclear`；關鍵欄位附逐字引用 `evidence`，由程式確認引用存在於原文。
- 提示詞有版本號；改提示詞必須同步改版號（為快取鍵一部分）。
- 截止時間以 UTC 儲存，同時保留原始時區。
- RQ 背景工作必須冪等：寫入前先以網址與內容雜湊檢查。
- Alembic 自動產生的遷移腳本須先人工讀過再套用（欄位改名易誤判為刪後新增）。worktree 裡只能套用到另開的測試資料庫（例如 `scholar_t<issue 編號>`，用 `DATABASE_URL` 指定）；真實資料庫等 PR 合併後，在 main checkout 套用（ADR-166）。
- 秘密放 `backend/.env`（不進 git）；`backend/data/snapshots/` 不進 git。

## 常用指令

```bash
docker compose up -d                                  # 啟動本機 PostgreSQL 與 Redis
cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app
cd backend && uv run uvicorn app.main:app --reload    # 本機 API 與已建置前端（ADR-073 按需手動啟動）
cd backend && uv run alembic upgrade head             # 套用遷移
cd frontend && npm ci && npm run build                # 安裝與建置（改 API 後先跑 npm run gen:api）
```

## 文件索引

- `docs/spec.md`：規格摘要　｜　`docs/adr.md`：架構決策與待決定清單　｜　`docs/progress.md`：目前進度
- `docs/decision-format.md`：架構選項說明格式　｜　`docs/architecture/README.md`：系統與資料表架構圖
