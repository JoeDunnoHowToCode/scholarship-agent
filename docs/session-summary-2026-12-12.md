# 整理：架構文件與部署評估（11-28 ～ 12-12）

這份文件只記錄做了什麼、觀察到什麼、目前的狀況。沒有提交進 git。

## 1. 做了什麼

1. **架構文件（PR #2，六種視圖）**
   - 內容：入口頁 `docs/architecture/README.md`；大地圖用 Structurizr DSL 匯出成 Mermaid；OpenAPI 檔；tbls 產生的資料表關係圖；dependency-cruiser 產生的前端依賴圖；import-linter 的後端分層規則；設計決策連到 `docs/adr.md`
   - CI 會重新產生文件並比對，不一樣就失敗（`scripts/check-docs.sh`）
   - 最後一個提交 `cacb578` 的 CI 三個 job 都通過（architecture、backend、frontend）
   - 分支 `feat/architecture-docs` 還在，本機與 GitHub 都有
2. **在 `docs/adr.md` 加了六條 ADR**（還沒提交）
   - ADR-142 後端 import 規則：記錄現況當基準線
   - ADR-143 大地圖用 Structurizr DSL
   - ADR-144 架構文件過期時 CI 失敗
   - ADR-145 架構圖用 Mermaid
   - ADR-146 部署走「全部上雲」，網頁與 API 放 Vercel（使用者 11-29 選 A）
   - ADR-147 雲端資料庫用 Google Cloud SQL for PostgreSQL（使用者 11-30 選 A）
   - 同時改了「待決定」表的 #44：剩下 worker 放哪裡、登入方式
3. **查部署缺什麼、安全性問題**：讀程式與 ADR、掃 git 歷史裡像金鑰的字串、跑 `npm audit`、量本機 Redis 的指令數
4. **查 Vercel 和資料庫服務的限制**：Vercel、Neon、Supabase、Upstash、Cloud SQL、Firebase、Memorystore 的官方文件與價格頁
5. **想查 Google 額度**：本機 `gcloud` 已登入，看得到 8 個專案，但帳單 API 沒開（開了算改設定，所以沒開），而且額度只有網頁上看得到；內建瀏覽器停在 Google 登入頁，登入要使用者自己來，之後沒有繼續

## 2. 觀察到什麼

### 部署前一定要處理的事

| # | 問題 | 證據 |
| --- | --- | --- |
| 1 | API 沒有登入，公開後任何人都能讀個人資料、改設定、用問答花 AI 費用（最多到每月上限 NT$7,000） | `backend/app/main.py` 沒有任何驗證；ADR-072；程式用寫死的 `CURRENT_USER_ID` |
| 2 | 和限制條件「不送可識別個人的資料到雲端」衝突 | ADR-001；ADR-146 記下了這個後果 |
| 3 | worker 放不了 Vercel | Vercel 免費方案每次最多 300 秒；常駐程式（Daemons，測試版）的額度約 9 天用完；排程一天最多一次、誤差 ±59 分 |
| 4 | 原文快照存在本機硬碟，約 647 MB | `backend/app/features/sources/fetch.py:43`；Vercel 的硬碟只有暫存區 |
| 5 | 程式綁在這台 Mac | launchd（`backend/app/features/pipeline/launchd.py`）、`data/logs`、資料庫與 Redis 預設 localhost；雲端 IP 比較容易被網站擋（#44 筆記） |

### 安全性

- npm 有 4 個中度漏洞，都來自 `shadcn` 指令工具底下的 `minimatch`（可能被用來讓工具卡住）；升到 `shadcn` 4.23.1 就修好，不是大版本升級。看起來不會進網頁，但沒確認
- git 歷史掃了 Google、Telegram、Tavily 三種金鑰格式：只找到 `docs/day-10.md` 裡測試 gitleaks 用的假金鑰
- Python 套件的漏洞沒查（本機沒有 `pip-audit`）
- repo 是公開的
- Vercel 免費方案可以開「Vercel Authentication → All Deployments」，正式網址也要登入 Vercel 才能看（官方文件確認過，不用付費）

### 數字與事實

- 資料庫目前 139 MB
- 本機 Redis 28 天處理 6,306,744 個指令，換算每月約 680 萬（含測試，測試用同一台 Redis 的第 15 號資料庫）；Upstash 免費每月 50 萬，照用量付費每 10 萬個 US$0.2，約每月 US$13
- Cloud SQL：透過 Firebase 開，前 3 個月免費（最小規格：記憶體 628 MB、硬碟 10 GB），之後每月約 US$9.37；查到的 pgvector 是 0.8.1，本機是 0.8.7，相容性沒測
- Firestore 不是 PostgreSQL，換過去要重寫資料層；Firebase Data Connect（新文件叫 SQL Connect）底層就是 Cloud SQL
- Google 額度只能用在 Google 的服務；Upstash、Supabase、Neon、Vercel 用不到

## 3. 目前狀況（12-12 確認）

### 架構文件

- PR #2 已關閉（台灣時間 12-08 清晨），由 PR #10 取代。#10 還沒合併
- #10 只留兩張圖（大地圖、資料表關係圖），不加 CI 檢查和套件，手動跑 `scripts/gen-docs.sh`（使用者 12-08 選 C）
- **衝突**：ADR-142（import-linter）、ADR-144（過期時 CI 失敗）和 12-08 的決定不一致；ADR-143（Structurizr）、ADR-145（Mermaid）在 #10 裡仍然成立。12-08 的決定本身還沒寫成 ADR。要改還是刪，待使用者決定

### 部署

- 已決定：全部上雲（ADR-146）、資料庫用 Cloud SQL（ADR-147）
- 還沒決定：worker 放哪裡、登入方式、Redis 用 Upstash 付費或其他
- 還不知道：Google 額度是哪一種、剩多少、何時到期（要在 Cloud Console 的「帳單 → 額度」頁看）
- 使用者要提供（都不是密碼）：用哪個專案（或開新的）、那個專案有沒有連帳單帳戶、每月預算警示金額
- 資料庫密碼和服務帳號金鑰由使用者自己寫進 `backend/.env`，不貼進對話

### 檔案

- 目前在 `main`
- `docs/adr.md` 有 126 行新增、1 行刪除沒提交：使用者自己的修改和上面六條 ADR 混在一起
- `docs/rag-decisions.md`、`docs/rag-plan.md` 沒有追蹤（不是這次的工作）
- 本機多裝了 tbls 1.97.0（Homebrew）

## 資料來源

- Vercel：<https://vercel.com/docs/functions/limitations>、<https://vercel.com/docs/deployment-protection>、<https://vercel.com/docs/daemons/limits>
- Cloud SQL / Firebase：<https://firebase.google.com/docs/sql-connect/pricing>、<https://cloud.google.com/sql/pricing>、<https://docs.cloud.google.com/sql/docs/postgres/release-notes>
- Supabase：<https://supabase.com/docs/guides/platform/free-project-pausing.md>
- Neon：<https://neon.com/docs/introduction/plans>
- Upstash：<https://upstash.com/pricing/redis>
- Memorystore：<https://cloud.google.com/memorystore/docs/redis/pricing>

## 12-12 整理補記

- PR #10（架構圖只留兩張）、PR #18、PR #19 已合併進 `main`（`eeca664`）。
- 原本未提交的 `ADR-142–147` 草稿已依 12-08 選 C 精簡重編為：`ADR-142`（Structurizr）、`ADR-143`（Mermaid）、`ADR-144`（只留兩張圖不加 CI）、`ADR-145`（全部上雲／Vercel）、`ADR-146`（Cloud SQL）；未生效的 import-linter 與 CI 檢查草稿已移除。本檔隨同該 PR 提交。
