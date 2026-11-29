# 留學獎學金 Agent

自動收集歐洲留學獎學金，依使用者條件評分並說明理由，用 Telegram 通知，在網頁列出獎學金與所需文件。目前是第一版：只有使用者本人，跑在本機。

## 合作方式（最重要）

- 使用者決定架構，Claude 負責實作。使用者的目標是學會 AI 工程師需要的知識。
- 每完成一個步驟，用繁體中文說明：做了什麼、為什麼這樣做、背後的 AI 或軟體工程概念。程式碼附上初學者看得懂的註解。
- 學習方式（2026-10-31 選「先預測」）：（2026-11-07 起暫停動手前的預測問題，使用者說不要再問；學習卡照寫）每個功能或修正動手前不再問預測問題。做完後寫一張學習卡，存進 `docs/learning/day-NN.md`，學習卡六段：問題（用例子講）、設計與放棄的做法、概念（名詞＋一句話＋這次的例子）、程式碼導讀（附檔案位置）、怎麼講出你做了什麼（30 秒版本，分清楚使用者的決定與 AI 的實作）、自我檢查（2–3 題）
- 一個階段一個階段做完，不要遇到問題就整個停下來：
  - 產品設計或軟體架構的選擇由使用者決定：包含 `docs/adr.md` 裡「待決定」的題目，以及任何新出現、會影響結構或難回頭的選擇。那個功能先不做完，繼續做不受影響的部分，問題統整到最後的報告，依 `docs/decision-format.md` 的格式說明；使用者選擇後，把決定追加成新的 ADR
  - 和架構無關的小問題（實作細節、命名、門檻數字等），Claude 直接決定，記在當天計畫的「Claude 自行決定」段落，讓使用者事後檢查
  - 可以替每個功能派 sub agent，由 Claude 當中樞分派工作、回答小問題
  - 使用者的選擇若和品質屬性或先前的 ADR 衝突，要明確指出後果（架構審查）
- 依「最後負責時刻」（ADR-014）：開始某一天的工作前，先處理 `docs/adr.md` 中排在那一天之前的待決定題目。
- 實作前先讀 `docs/adr.md` 的「已決定」，技術組合以那裡為準。
- 每完成一天，更新 `docs/progress.md`。
- 一律走 PR，不直接推 main（2026-11-29 起，取代原本「直接在 main 上 commit」的規定；流程與理由見 `docs/agent-workflow-plan.md`）。推之前先在 `backend/` 跑完整檢查：`uv run pytest && uv run ruff check . && uv run mypy app`；前端有改的話，再在 `frontend/` 跑 `npm run build`（含型別檢查）。
- 不寫目前無法測試的程式。例如沒有 OpenAI 金鑰，就先不寫 OpenAI 轉接頭。
- 不要要求使用者把 API 金鑰貼進對話；請使用者自己寫進 `backend/.env`。

## Agent 工作流程（docs/agent-workflow-plan.md）

- **先有 issue 才動工**（範本 `.github/ISSUE_TEMPLATE/task.md`）：
  - 使用者叫你做的：從使用者核准的計畫，每條 checklist 開一個 issue，標 `from-plan`
  - 你自己發現的（bug、漏洞、開發者不容易注意到的問題）：開 issue 標 `needs-approval`，在 session 告訴使用者，等使用者加 `approved` 才動工。**不要自己加 `approved`**
- **動工前要問使用者的門檻**，寫進 issue 的「需要核准的項目」：資料庫結構變更、刪除資料或改寫 git 歷史、對真人發出東西（Telegram 等通知）、會花錢（例如換更貴的模型）、新增依賴套件、架構決定（新的全專案規矩）。其他小決定自己做，記在計畫的「Claude 自行決定」
- **不准降低檢查標準**（測試、型別、lint、CI、分層規則）。唯一例外：功能改了、舊檢查不適用，要在 issue 的「檢查變更」寫哪個檢查、為什麼
- **PR 流程**：在 worktree 開分支 → TDD → 開 draft PR（範本 `.github/pull_request_template.md`，內文 `Closes #N`）→ CI 全綠後 `gh pr ready` 觸發 Claude 審查 → 失敗就 `gh pr ready --undo`、修、再 ready，最多 3 輪，之後停下來告訴使用者。**不要 merge**，由使用者 merge
- **改到 UI**（`frontend/src/pages`、`components`、`.css`）：啟動網頁後跑 `cd frontend && node scripts/screenshot.mjs --pr <PR 編號> <網址>`，把截圖傳到 session，PR 的「## 截圖」寫 session 名稱、檔案路徑和打開的指令

## 目標與限制

| 主題 | 決定 | ADR |
| --- | --- | --- |
| 品質屬性 | 盡快做出能用的版本、學習價值與作品集、結果準確可信 | 001 |
| 限制 | 每月 AI 費用上限 NT$7,000；不送可識別個人的資料到雲端 | 001、012、013、049 |

## 程式規範

- 資料夾：`backend/app/features/<功能>/` 放路由、邏輯與資料表類別；`backend/app/core/{llm,notify,fetch}/` 放插座與轉接頭；`backend/app/shared/` 放 db 與 settings
- 每個資料表類別另有給 API 用的 Pydantic 模型；API 不直接回傳資料表物件
- 存取個人資料的函式一律把 `user_id` 當必要參數
- 覆寫獎學金資料與寫入變更紀錄要在同一個交易內
- JSONB 欄位要整個重新指定，不要原地修改字典（否則 SQLAlchemy 偵測不到變更）
- 列表查詢關聯資料時用 `selectinload`，避免 N+1 查詢
- 抽取用的 Pydantic schema：可能缺的欄位允許 null 或 unclear；關鍵欄位附逐字引用的 evidence，並用程式確認引用真的存在於原文
- 提示詞有版本號；改提示詞必須改版本號（它是快取鍵的一部分）
- 截止時間以 UTC 存，同時保留原始時區
- RQ 的工作必須冪等：重複執行結果相同，寫入前先用網址與內容雜湊檢查
- Alembic 自動產生的遷移腳本要先讀過再套用（欄位改名會被誤判成刪除再新增）
- 秘密放在 `backend/.env`，不進 git；`backend/data/snapshots/` 也不進 git

## 常用指令

```bash
docker compose up -d                            # 在 repo 根目錄啟動 Redis 與 PostgreSQL
cd backend
uv run uvicorn app.main:app --reload            # 啟動 API；建置過前端的話，網頁也在 http://127.0.0.1:8000/（ADR-073：要用時才手動啟動）
uv run rq worker                                # 啟動背景 worker
uv run alembic revision --autogenerate -m "說明"  # 產生遷移，讀過再套用
uv run alembic upgrade head                     # 套用遷移
uv run python -m app.features.scholarships.extract --amounts-only  # 改了金額的核對規則後重新核對（不呼叫 AI）
uv run pytest && uv run ruff check . && uv run mypy app

cd frontend
npm ci                                          # 照 package-lock.json 安裝（版本寫死，不執行套件的安裝腳本）
npm run dev                                     # 開發用的網頁（Vite），/api 轉發到 8000
npm run gen:api                                 # 後端 API 改了之後，重新產生 TypeScript 型別
npm run build                                   # 建置（含型別檢查），之後只開 FastAPI 就能用
```

## 文件

- `docs/spec.md`：規格摘要（範圍、資料模型、評分、通知與維護規則、開發排程、成本粗估）
- `docs/adr.md`：架構決策紀錄與待決定清單
- `docs/decision-format.md`：向使用者說明架構選項的格式
- `docs/day-NN.md`：每一天的步驟與完成標準
- `docs/progress.md`：目前做到哪一天
- 完整的學習筆記與圖解在使用者的 claude.ai 文件「留學獎學金 Agent 規格書 v1」
