# 沒錢也要飛｜留學獎學金 Agent

[![CI](https://github.com/JoeDunnoHowToCode/scholarship-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/JoeDunnoHowToCode/scholarship-agent/actions/workflows/ci.yml)

> An AI agent that collects European master's scholarships for a Taiwanese student: it discovers official sources on its own, extracts and verifies the details against the original page, scores each scholarship against the user's profile, and sends Telegram alerts. Python / FastAPI / PostgreSQL + pgvector / RQ / Gemini / React.

自動收集歐洲碩士獎學金的 AI agent：自己去官方網站找來源，抽出截止日、國籍資格、學位、金額，**用程式核對每一項在原文裡找得到依據**，依你的條件評分並說明理由，有新的、要截止的就用 Telegram 通知你。

公開唯讀網站「**[沒錢也要飛](https://nomoneyfly.vercel.app)**」（Find Scholarship）部署在 Vercel（新加坡）＋ Neon PostgreSQL，免登入就能查詢歐洲留學獎學金；每日檢查、個人資料、評分與工作台留在 Mac 本機，每天檢查收尾後把公開資料單向同步到雲端（ADR-162、170）。

## 它做什麼

- **定期檢查**：約 450 個啟用中的官方來源（2026-12-30 查資料庫為 452 個，含 Erasmus Mundus 學程、各國政府、大學），網頁和 PDF 都抓，內容沒變就不重抽。使用中的每週檢查一次；還沒抽出獎學金的新來源與目錄頁每天；封存的每週、資料過舊的每月（ADR-148、058）。排程器每天跑一輪，挑出到期的來源
- **抽取＋核對**：Gemini 照 schema 抽取，每個關鍵欄位附逐字引用，程式確認引用真的在原文裡（ADR-008）
- **評分**：國籍、學位由程式判斷；領域契合由 AI 評，附一句理由（ADR-055、059）
- **發掘 agent**：
  - 自動：每天檢查收尾後，替消失的網站找新官網（ADR-149、096）
  - 手動執行（2026-12-14 起不再自動跑，ADR-149）：逐校找，從英國與北歐的官方大學名單（320 所）出發，自己在學校網站裡找國際碩士獎學金頁
  - 手動執行：搜尋補漏，找政府、基金會等大學以外的獎學金
- **品質把關**：agent 提交的只是候選，要通過四條規則與內容去重才加入（ADR-078、097）
- **通知**：新獎學金、新年度公布、截止提醒、資料變更、每日檢查報告（ADR-062、076、093）
- **網頁**：訪客看得到首頁、列表、詳細頁（每個欄位附原文）與關於；自己用的工作台多了今天、適合度與混合搜尋、核對結果、問答（附出處）、通知、個人資料、設定、紀錄

## 架構

```mermaid
flowchart LR
  subgraph agent[發掘 agent：只有找新網址自動，其餘手動]
    U[官方大學名單] --> W[逐校找：手動]
    T[Tavily 搜尋] --> S[搜尋補漏：手動]
    N[找新網址：每天自動]
  end
  W --> C[候選來源]
  S --> C
  N --> SRC
  C --> SRC[來源清單]
  SRC --> F[到期檢查：使用中每週、新來源每天，抓官網、PDF]
  F --> E[Gemini 抽取]
  E --> V[程式核對原文引用]
  V --> R{候選：四條規則＋去重}
  R -->|加入| DB[("本機 PostgreSQL＋pgvector")]
  V --> DB
  DB --> M[依你的條件評分]
  M --> TG[Telegram]
  DB --> WEB["本機工作台網頁"]
  DB -->|每日檢查後單向同步公開資料| NEON[("Neon PostgreSQL")]
  NEON --> VERCEL["Vercel 公開唯讀網站（沒錢也要飛）"]
```

- 固定流程用一般 Python 函式，由 RQ 背景工作串接；只有「發掘」用 agent（ADR-002、007、082）
- agent 迴圈自己寫（不用框架）：Gemini 函式呼叫，工具只有搜尋、讀網頁、提交三種，而且只能打開或提交這次看過的網址（ADR-082、084）
- 每次 AI 呼叫都記錄費用，達到每月上限（NT$7,000）就自動暫停（ADR-049、089）
- 個人資料只把科系與想讀的領域送給 AI；國籍等其他欄位只在本機用（ADR-055、087）
- 公開唯讀網站部署在 Vercel（新加坡）＋ Neon PostgreSQL，每日檢查收尾後由 Mac 單向同步公開資料，僅把訪客搜不到的關鍵字帶回 Mac 紀錄頁（ADR-162、170）

## 重要的設計決定

所有決定都記在 [docs/adr.md](docs/adr.md)（ADR-001 到 172），每一條寫了「決定、理由、後果」。幾個代表性的：

| 問題 | 做法 | ADR |
| --- | --- | --- |
| AI 抽錯怎麼辦 | 關鍵欄位附逐字引用，程式確認引用存在於原文，再由 AI 判斷引用撐不撐得起值 | 008、045 |
| 網頁每天都在變（更新時間、新聞） | 只看和獎學金有關的段落算指紋，沒變就不花錢重抽 | 079 |
| agent 被網頁上的指令騙 | 工具最小化、看不到個資、提交的只是候選，還要過規則與去重 | 084、078、097 |
| 怎麼知道換模型會不會比較好 | 固定樣本、同一份快照，比較有根據率、穩定度、一致率，再人工抽查不一致的地方 | 098 |
| 怎麼避免改壞 | TDD（紅燈、綠燈分開 commit）＋ GitHub Actions | 099 |

## 技術組合

| 層 | 用的東西 |
| --- | --- |
| 後端 | Python 3.13、FastAPI、SQLAlchemy 2、Alembic、RQ（Redis） |
| 資料庫 | PostgreSQL 18＋pgvector 0.8.7（Docker） |
| AI | Gemini 3.5 Flash-Lite（抽取、評分、agent）、gemini-embedding-2（向量），透過 LangChain 的轉接頭 |
| 搜尋 | Tavily |
| 前端 | React、TypeScript、Vite、TanStack Query、shadcn/ui |
| 通知 | Telegram Bot API |
| 檢查 | pytest（849 個後端測試、106 個規則腳本測試）、ruff、mypy、gitleaks（commit 前掃金鑰）、GitHub Actions |

## 在本機跑

需要：macOS、Docker Desktop、[uv](https://docs.astral.sh/uv/)、Node 22。

```bash
docker compose up -d                                   # PostgreSQL＋pgvector、Redis
cd backend
uv sync
uv run alembic upgrade head                            # 建資料表
uv run python -m app.features.sources.seed             # 3 個起始來源
uv run python -m app.features.discovery.universities --load   # 官方大學名單
```

金鑰寫進 `backend/.env`（不進 git）：

```
GOOGLE_API_KEY=…        # Gemini（付費方案，內容不用於改善產品）
TAVILY_API_KEY=…        # 發掘 agent 的搜尋
TELEGRAM_BOT_TOKEN=…    # 通知（先在 Telegram 對機器人按 Start，再執行 uv run python -m app.core.notify.setup）
```

```bash
uv run python -m app.features.pipeline.run              # 手動跑一次每天的檢查
uv run python -m app.features.pipeline.launchd install  # 登入後自動啟動 worker 與排程器
uv run uvicorn app.main:app                             # 網頁與 API（先在 frontend/ 執行 npm ci && npm run build）
```

檢查：

```bash
cd backend && uv run pytest && uv run ruff check . && uv run mypy app
cd frontend && npm run build
```

## 模型評估

2026-11-10 用 57 個來源的同一份快照，比較 `gemini-3.5-flash-lite` 與 `gemini-3.1-flash-lite`（各抽 2 次、共花約 NT$57.71、0 失敗，完整數據見 [docs/eval/2026-11-10.md](docs/eval/2026-11-10.md)）：

- **有根據率與費用接近**：兩者在國籍、學位、截止日、金額的有根據率各有高低（82%/82%/69%/90% 對 83%/85%/64%/89%），單一來源成本幾乎相同（NT$0.26 對 NT$0.25）
- **穩定度**：同一份原文抽兩次四欄全同，3.5 為 70%、高於 3.1 的 54%
- **限制與結論（ADR-147）**：人工抽查不一致的 10 筆（3.5 對 3、3.1 對 5、都錯 2），樣本太小分不出高下；綜合穩定度較高且不需全部重抽，維持使用 **Gemini 3.5 Flash-Lite**

## 費用

- 每天的檢查：只有相關段落變了才重抽（ADR-079），每次約 NT$0.2
- 發掘 agent：每次執行上限 NT$2，逐校找平均每所約 NT$0.4
- 每月上限 NT$7,000，到了就自動暫停 AI 步驟；網頁的「紀錄」頁看得到本月花了多少、哪個功能最花錢

## 文件

- [docs/spec.md](docs/spec.md)：規格摘要
- [docs/adr.md](docs/adr.md)：架構決策紀錄
- `docs/day-NN.md`：每一天的計畫與完成標準（附每一項的驗證結果）

## 資料與授權

- 公開網站的雲端資料庫（Neon）只透過允許清單（`backend/app/features/publish/cloud.py`）單向同步獎學金公開欄位、申請期、文件要求、可通知的變更紀錄，以及官網抓不到時的最後看到時間；個人資料（`profiles`、`matches`、`events`、`users` 等內部表）與抓下來的原始網頁不會送到公開網站的資料庫，也不在這個 repo 裡（ADR-170）
- 抓取遵守 robots.txt、每個網站限速、被擋就停（回 403 時會改報自己的名字再試一次），不偽裝成瀏覽器、不破解驗證碼（ADR-028、169）
- 來源的內容依各自的授權，例如 EACEA 為 CC BY 4.0、教育部為政府資料開放授權條款
