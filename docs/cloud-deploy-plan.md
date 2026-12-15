# 留學獎學金 Agent：全部上雲部署計畫（Gate 1）

狀態：**已核准**（2026-12-15，使用者於 Gate 1 核准）

- **軌道**：一般功能（Gate 1–3，拆分為階段 0–6 共 7 個獨立 Issue／PR 推進）
- **基準狀態**：遠端 `main` 為 `54c7951`（PR #39 `ADR-148`–`152`、PR #41 更新鈴鐺遷移 `e7b2c4d9a1f0`、PR #43 `auto-sync-main` hook 均已合併）；尚未修改任何程式碼、未更動雲端設定、未啟用任何付費服務
- **預估總工時**：約 16–22 小時（可分批合併，每個階段獨立驗證）
- **隱私原則**：**階段 6 正式切換前，雲端資料庫全程只使用假資料／種子資料，不先送真實個資上雲**

---

## 一、已拍板架構與新增 ADR（階段 0 寫入 `docs/adr.md`）

既有已提交決策：`ADR-145`（全部上雲，網頁與 API 放 Vercel）、`ADR-146`（資料庫用 Cloud SQL for PostgreSQL 台灣 `asia-east1`）、`ADR-147`（抽取模型維持 `gemini-3.5-flash-lite`）。階段 0 將追加下列 3 條 ADR 並更新待決定 `#44`：

### ADR-153 雲端背景工作與排程改用 Cloud Run Jobs + Cloud Scheduler，移除雲端 Redis／RQ（#44，使用者選 1B，修改 ADR-004、006，定案 ADR-118）
- **決定**：雲端背景抓取／抽取／評分／通知／發掘（`new_url`）改跑在 `asia-east1` 的 **GCP Cloud Run Jobs**，由 **Cloud Scheduler（`Asia/Taipei`）** 每日定時觸發；移除雲端 Redis 與 RQ，改用 PostgreSQL `run_sources` 表追蹤每輪各來源執行結果；網頁 `PUT /api/profile` 觸發的重評分由 Vercel API 呼叫 Cloud Run Jobs `:run` REST API 啟動單次評分 Job。
- **理由**：RQ 常駐輪詢月均約 680 萬次指令，超出託管 Redis 免費額度（每月約 US$13–35 且無法使用 GCP 額度）；搭配 `ADR-148`–`152` 瘦身後每日執行時間短，Cloud Run Jobs 台灣 Tier 1 免費額度（每月 240,000 vCPU-s、450,000 GiB-s）即可涵蓋多數用量，且免維運 Linux VM、與 Cloud SQL 同區零跨區延遲。
- **架構審查後果**：修改 `ADR-004`/`006` 的 Redis／RQ 依賴（本機 `rq` 與 `launchd` 保留至階段 6 觀察穩定後再另案清理）；短期內需新增 `run_sources` 表與雲端批次進入點 `pipeline/cloud.py`。

### ADR-154 公開唯讀區＋Google OAuth（OIDC）白名單保護區＋極簡 `users` 表（#44，使用者選 2B＋範圍 1＋選項 A，取代 ADR-072）
- **決定**：
  1. **公開唯讀區（免登入、NT$0 AI 費用）**：`GET /health`、`GET /api/scholarships`、`GET /api/scholarships/{id}` 供外部訪客（例如 Threads 宣傳流量）瀏覽獎學金資料；未登入時移除個人分數、個人化申請期篩選、未讀鈴鐺狀態，且搜尋僅走關鍵字比對，不呼叫 `GeminiEmbedder`。
  2. **保護區（Google OAuth 白名單 `role='admin'`）**：`/api/profile*`、`/api/matches*`、`/api/ask*`、`/api/events*`、`/api/settings*`、`/api/discovery/sources*`、`/api/costs*`、`/api/agent-runs*` 與 `POST /api/scholarships/{id}/seen` 一律需登入且為白名單管理員（未登入回 `401`，非白名單回 `403`）；登入後於列表／詳情頁啟用語意搜尋、個人評分與更新鈴鐺。
  3. **極簡 `users` 表**：新增 `users(id, google_sub, email, role, created_at)`，預置擁有者白名單為 `id = 1` 以沿用現有 `user_id = 1` 資料，並保存 `google_sub` 供未來 v2 多人版與 `presenceCV` 帳號對齊。
- **架構審查後果**：取代 `ADR-072` 的本機無驗證策略；`ADR-052`（多人問答模型與配額）與 `#29`（多人 Telegram Webhook）維持延後至 v2 多人版。

### ADR-155 原文快照改走 `core/storage/` 插座並存放於 GCS 台灣區（#44，使用者選 3 放台灣，補充 ADR-005）
- **決定**：在 `backend/app/core/storage/` 定義 `SnapshotStore` 插座（`LocalSnapshotStore` 與 `GcsSnapshotStore`），雲端快照存於 `asia-east1` Standard 私有 GCS bucket，資料庫 `snapshots.file_path` 維持相對路徑不變。
- **理由**：與 Cloud Run Jobs 同區傳輸費用 US$0（避開美國免費區讀回亞洲約 US$0.08–0.12/GB 的跨區流量費）；926 MB（5,694 檔）儲存費僅約 US$0.02／月且可抵 GCP 額度。
- **架構審查後果**：補充 `ADR-005` 插座清單（於 `llm`/`notify`/`fetch` 外新增 `storage`），讓本機測試與雲端部署無縫切換，且零資料庫遷移成本。

---

## 二、需要使用者核准的門檻項目（Autonomy Thresholds）

> 未來各階段開 `from-plan` Issue 時，會將對應項目填入 `## 需要核准的項目` 以符合 `pr-policy` R3。

| 門檻 | 階段 | 項目說明 |
| --- | --- | --- |
| **1. 資料庫遷移** | 階段 1 | 新增 `users` 表（`id`, `google_sub`, `email`, `role`, `created_at`），預置 `id = 1` 給擁有者 |
| **1. 資料庫遷移** | 階段 4 | 新增 `run_sources` 表（`id`, `run_id`, `source_id`, `status`, `detail`, `error`, `attempts`, `finished_at`） |
| **5. 付費雲端服務** | 階段 2–5 | GCS `asia-east1`（約 US$0.02／月）、Cloud SQL PG 17 `db-f1-micro`（額度用完後約 US$9.37／月；**建置前先設帳單預算警示**）、Cloud Run Jobs + Scheduler（預期免費層級內）、Vercel Hobby（US$0／月） |
| **6. 依賴套件** | 階段 1 | 前端修補 6 漏洞（升 `react-router@8.5.4`、`shadcn@4.24.1`、`npm audit fix`）；後端將 `uv.lock` 既有 `google-auth` 明確列進 `pyproject.toml`（0 新下載） |
| **6. 依賴套件** | 階段 2–3 | 後端新增 `google-cloud-storage`（階段 2）與 `cloud-sql-python-connector[psycopg]`（階段 3） |
| **8. 全專案慣例** | 階段 0、6 | 追加 `ADR-153`–`155`（階段 0）；正式切入真實個資前更新 `ADR-001` 與 `AGENTS.md` 限制條件文字（階段 6） |

---

## 三、設計草圖（資料模型、介面、邊界與不在範圍）

### 1. 資料模型

1. **`users`**（`backend/app/features/auth/models.py`，階段 1）：
   - `id: BigInteger Identity PK`（遷移後調整 sequence `>= 2`，保留 `id = 1` 給擁有者白名單）
   - `google_sub: String(255) UNIQUE NULL`（Google OIDC `sub`，首次登入寫入並作為永久主識別碼）
   - `email: String(320) UNIQUE NOT NULL`（小寫正規化）
   - `role: String(16) NOT NULL`（`"admin"` 或 `"user"`）
   - `created_at: DateTime(timezone=True) NOT NULL`
2. **`run_sources`**（`backend/app/features/pipeline/models.py`，階段 4）：
   - `id: BigInteger Identity PK`
   - `run_id: BigInteger FK(runs.id, ondelete="CASCADE") NOT NULL`
   - `source_id: BigInteger FK(sources.id, ondelete="CASCADE") NOT NULL`
   - `status: String(32) NOT NULL`（對應既有 `process_source` 結果碼與 `pending`/`failed`）
   - `detail: Text NULL`、`error: Text NULL`、`attempts: Integer NOT NULL DEFAULT 0`、`finished_at: DateTime(timezone=True) NULL`
   - `UNIQUE(run_id, source_id)`：同一輪重跑同一來源時覆寫該列，確保冪等不重複統計。

### 2. 模組與介面規劃（分 6 個實作階段）

#### 階段 0：計畫檔與 ADR 定案（約 30 分鐘）
- 將核准後的計畫寫入 `docs/cloud-deploy-plan.md`，於 `docs/adr.md` 追加 `ADR-153`–`155` 並更新待決定 `#44`（不含任何程式碼變動）。

#### 階段 1：套件漏洞修補、Google OAuth 驗證與公開／保護分流（約 4–5 小時）
- **漏洞修補**：
  - `frontend/package.json`：升級 `react-router` → `8.5.4`、`shadcn` → `4.24.1`（`shadcn` 保留於 `dependencies`，因 `src/index.css` 匯入 `shadcn/tailwind.css`），並修補 `cross-spawn`（critical）與 4 個 `minimatch`（moderate），目標 `npm audit` 0 漏洞。
  - 後端跑 `uvx pip-audit` 盤點現有依賴；若有可升級修補的漏洞一併處理或記錄。
- **後端驗證模組**（`backend/app/features/auth/`，0 個新安裝認證套件，複用既有 `google-auth` + `httpx` + 標準庫 `hmac`）：
  - `session.py`：HMAC-SHA256 簽章 Session Cookie（`uid`/`role`/`exp`，以 `hmac.compare_digest` 防計時攻擊、重新登入一律重簽新 Cookie 防 session fixation；`HttpOnly; SameSite=Lax; Path=/`，非本機 HTTP 自動加 `Secure`）。
  - `google.py`：Google OIDC 授權碼流程（產生加密隨機 `state` 存入短效 `HttpOnly` Cookie 防 CSRF；以 `httpx` 交換 token；用 `google.oauth2.id_token.verify_oauth2_token` 驗證簽章、`aud`、`iss` 與 `email_verified`）。
  - `deps.py`：`optional_user`（解析有效 Cookie 並查 `users`）與 `require_admin`（未登入 `401`、非 `admin` `403`）。預設 `auth_mode="google"` **fail-closed**（缺設定一律拒絕，絕不靜默放行）；僅本機開發且未處於 `VERCEL` 環境時允許明確設 `AUTH_MODE=local_owner`。
  - `api.py`：`GET /api/auth/me`、`GET /api/auth/login`、`GET /api/auth/callback`、`POST /api/auth/logout`，掛載於 `backend/app/main.py`。
- **路由保護與公開資料過濾**：
  - 於 `profile`、`matching`、`search(ask)`、`notifications(events)`、`settings`、`costs` 等 router 加上 `dependencies=[Depends(require_admin)]`，並於 `POST /api/scholarships/{id}/seen` 加相同保護（不改動原函式簽章，保留既有的直接函式呼叫測試）。
  - `backend/app/features/scholarships/api.py` 的 `list_scholarships` 與 `read_scholarship` 注入 `user: OptionalUser = None`：未登入時跳過 `get_profile`（`nationality = None`）、跳過 `best_matches` 與 `Match` 查詢、跳過 `unseen_scholarship_ids`（`has_unseen_changes = False`、`changes[*].unseen = False`）、`scores_outdated = False`，且有 `q` 時只跑 `keyword_ranking`（`semantic = False`，NT$0 AI 費用）。
- **前端公開／登入 UI**（`frontend/src/App.tsx`、`frontend/src/api/client.ts`、`frontend/src/pages/ScholarshipList.tsx`、`frontend/src/pages/ScholarshipDetail.tsx`）：
  - 啟動呼叫 `GET /api/auth/me`；未登入時導覽列僅顯示「獎學金」＋「登入」按鈕（隱藏問答／通知／更多），直接進入受保護路由顯示引導登入卡片。
  - 未登入時列表不套用「還沒評分」分組（改按開放中／近期截止平鋪排序），搜尋提示改為「公開瀏覽僅使用關鍵字搜尋」（不誤報 AI 故障）；詳情頁隱藏「評分」頁籤且不呼叫 `POST /seen`。
  - 跑 `npm run gen:api`、`npm run build`，並以 Playwright 產出桌面與手機截圖填入 PR `## 截圖`（`pr-policy` R5）。

#### 階段 2：926 MB 快照改走 `SnapshotStore` 插座並上傳 GCS（約 3–4 小時）
- 新增依賴 `google-cloud-storage`；新增 `backend/app/core/storage/{base,local,gcs}.py`：
  - `SnapshotStore` Protocol：`read_bytes(key: str) -> bytes`、`write_bytes(key: str, data: bytes, *, content_type: str | None = None) -> None`、`exists(key: str) -> bool`。
  - `LocalSnapshotStore`（含路徑穿越檢查）與 `GcsSnapshotStore`（缺失物件轉拋 `FileNotFoundError`，與本機語意一致）。
  - 設定新增 `snapshot_backend: Literal["local", "gcs"] = "local"`、`gcs_snapshot_bucket: str | None = None`、`gcs_snapshot_prefix: str = ""`。
- 改寫全部 **7 支**直接讀寫 `SNAPSHOT_DIR` 的後端模組（含隱藏的 PDF 轉錄快取）：
  1. `backend/app/features/sources/fetch.py`（寫入原始檔）
  2. `backend/app/features/sources/catalogue.py`（讀目錄 HTML）
  3. `backend/app/features/scholarships/extract.py`（讀 HTML/PDF）
  4. `backend/app/features/scholarships/pdfs.py`（讀 HTML 抽 PDF 連結）
  5. `backend/app/features/search/index.py`（讀 HTML 與 PDF `.transcribe-1.json`）
  6. `backend/app/features/documents/transcribe.py`（讀 PDF 並讀寫 `<key>.transcribe-1.json` sidecar 快取，避免雲端重複付費轉錄）
  7. `backend/app/features/scholarships/replay.py`（離線重播工具相容本機與插座）
- 新增上傳與驗證腳本 `backend/scripts/sync_snapshots.py`：比對已存在物件雜湊增量上傳，完成後核對檔案總數（5,694 檔）與抽樣雜湊（待取得 GCP 專案後執行實際上傳）。

#### 階段 3：Cloud SQL PostgreSQL 17 建置與 pgvector 0.8.5 相容性測試（約 2–3 小時，*需先提供 4 項 GCP 資訊並設帳單警示*）
- 新增依賴 `cloud-sql-python-connector[psycopg]`。
- 更新 `backend/app/shared/settings.py`、`backend/app/shared/db.py` 與 `backend/migrations/env.py`：
  - 抽出 `build_engine(poolclass=...)`：若設 `CLOUD_SQL_INSTANCE`，以 `Connector(refresh_strategy="lazy")` 建立連線；支援 `db_pool_mode="serverless"`（`NullPool` 或 `pool_size=1, max_overflow=1, pool_pre_ping=True`）避免 Vercel 冷啟動撐爆 `db-f1-micro` 連線數上限。
- 於使用者指定 GCP 專案（`asia-east1`）建立測試用 Cloud SQL PG 17 實例（**密碼與服務帳號金鑰由使用者寫入 `backend/.env`／Secret Manager，絕不貼進對話**）。
- 對 Cloud SQL 測試庫執行 `alembic upgrade head`、查詢 `pg_extension` 確認 `vector` 版本（預期 `0.8.5`）、執行種子資料與完整 `pytest`（驗證 `VECTOR(1536)` 寫入、`cosine_distance()` 搜尋與去重全綠）。

#### 階段 4：Cloud Run Jobs、Cloud Scheduler 與資料庫追蹤（約 4–5 小時）
- 新增 `run_sources` 遷移與 ORM 模型，並新增 `backend/app/features/pipeline/cloud.py`：
  - `daily` 子命令：沿用 `decide_start`/`STALE_RUN` 背壓與 `auto_reset_breaker`，寫入 `run_sources`，執行各到期來源（暫時性網路錯誤在同輪內短退避重試 3 次，例如 5s／15s／45s；永久失敗記 `unreachable`；AI 費用或額度異常開斷路器），收尾由 `run_sources` 取代 RQ `summarize_dependencies`/`source_outcomes` 產生報告、跑 `cycles` → `dedup` → `score_today` → `generate` → `send_events` → `discover_today`。
  - `score` 子命令：單獨執行 `score_today` + `send_events`。
- 更新 `backend/app/features/profiles/api.py` 的 `score_soon()`：依 `settings.worker_mode: Literal["rq", "cloud_run", "inline"]` 分派；`cloud_run` 模式直接以既有 `google-auth` + `httpx` 呼叫 Cloud Run Jobs v2 `:run` REST API（不額外安裝大型 `google-cloud-run` SDK）。
- 解除 Mac 綁定：`online_check_url` 允許設空字串跳過 `captive.apple.com`；雲端模式調整 `backend/app/features/pipeline/jobs.py` 與 `backend/app/features/pipeline/report.py` 的斷路器／日誌提示文案；日誌輸出 `stdout` 給 Cloud Logging。
- 新增 `backend/Dockerfile` 建置並部署 Cloud Run Jobs（`daily`、`score`）與 Cloud Scheduler（`Asia/Taipei`）；以少數測試來源實測完整管線並量測雲端 IP 的 403/429 阻擋率（`#44` 風險驗證）。

#### 階段 5：Vercel 部署網頁與 FastAPI（Staging 測試環境，約 2–3 小時）
- 新增 `vercel.json` 與 FastAPI 入口設定，由 Vercel CDN 提供 `frontend/dist`（含 SPA fallback）、由 Python Function 承接 `/api/*` 與 `/health`（保留本機 `app.frontend()` 運作），並檢查未壓縮 bundle 體積 < 500 MB。
- 設定 Vercel 環境變數（連向 Cloud SQL 測試庫與 GCS bucket）及 Google OAuth Redirect URI。
- 於 Preview 網址執行自動化煙霧驗證（公開路由回 `200`、全部受保護端點未登入回 `401`，並以 Playwright 驗證未登入公開頁面渲染與關鍵字搜尋），以及完成人工端對端檢核（Google 白名單登入、改假個資觸發 Cloud Run `score` Job、問答、設定頁與更新鈴鐺）。

#### 階段 6：修改 ADR-001、匯入真實資料與正式切換（約 1–2 小時）
- 開立獨立 PR 更新 `docs/adr.md`（`ADR-001` 限制條件改為「個人資料僅存於受登入保護的個人雲端實例，不對未登入者公開；送給第三方 AI／搜尋的內容仍依 ADR-012、055、087 限縮」）與 `AGENTS.md`（順手修正第 3、10 行誤寫的 `ADR-146、147` → `ADR-145、146`）。
- 確認 AI Studio 每月費用上限 `429` 狀態（12-12 紀錄）是否已解除。
- 安全匯入真實資料庫與切換正式環境（相容 Cloud SQL 非 superuser，不使用 `--disable-triggers`）：
  1. 停掉本機 `launchd` 並先以 `pg_dump -Fc` 留存本機完整備份。
  2. **先於本機執行 `uv run alembic upgrade head`**，確認本機與雲端 `alembic current` 版本完全一致（已含階段 1 `users` 與階段 4 `run_sources`）。
  3. 於 Cloud SQL 建立**全新空白正式庫**（如 `scholar_prod`，保留階段 3–5 的測試庫不動作退路）並預先啟用 `vector` 擴充（`0.8.5`），再以 `pg_dump --format=custom --no-owner --no-privileges --exclude-table=run_sources` 匯出本機並以 `pg_restore --no-owner --no-privileges` 匯入正式庫；若改匯入已預先建好 schema 的資料庫，則改用 `--data-only` 且明確排除 `alembic_version` 與 `users`，避免版本表衝突與覆蓋權限紀錄。
  4. 還原後驗證 `alembic current`、`pg_extension`（`vector`）、主要資料表筆數與 `IDENTITY` sequence 校準，並確認 `users` 擁有者白名單列（`id = 1, role = 'admin'`）存在（首次 Google 登入自動綁定 `google_sub`，不依賴測試庫資料）。
  5. 補跑一次增量 GCS 快照同步，正式切至 Vercel Production 與啟用 Cloud Scheduler。
- 連續觀測 3–7 天每日報告、雲端 IP 阻擋率與帳單警示；穩定後另開收尾 PR 移除不再使用的 `rq`/`redis`/`launchd.py`，執行 `scripts/gen-docs.sh` 更新架構圖（`ADR-144`）並更新 `docs/progress.md`。

### 3. 邊界情況與已知風險
- **Auth Fail-Closed**：未設 `GOOGLE_OAUTH_CLIENT_ID`／`SESSION_SECRET` 時保護區一律 `401`、`/api/auth/login` 回 `503`；若偵測到 `VERCEL` 環境變數，強制禁止 `AUTH_MODE=local_owner`。
- **`users` 主鍵序號**：預置擁有者 `id = 1` 後必須同步 `pg_get_serial_sequence('users', 'id')`，防止日後第 2 位使用者註冊撞主鍵。
- **`pg_restore` 與 Cloud SQL 權限／版本對齊**：Cloud SQL 非 superuser，不可依賴 `--disable-triggers`，且測試庫不與正式資料混用；匯入前本機必須先升至同版 `alembic head`，建立全新空白正式庫還原（或 `--data-only` 排除 `alembic_version` 與 `users`）並於還原後驗證 sequence 與表筆數。
- **既有測試相容**：既有的 7 支直接呼叫路由函式的測試透過 `APIRouter(dependencies=[Depends(require_admin)])` 與預設 `user: OptionalUser = None` 無痛保留；僅 3 支 `TestClient` 測試（`test_settings_api.py`、`test_costs_api.py`、`test_bell_db.py`）在現有 `db` fixture 補上 `dependency_overrides` 模擬已登入管理員。
- **PDF 轉錄 sidecar 快取**：`documents/transcribe.py` 與 `search/index.py` 讀寫的 `<key>.transcribe-1.json` 必須納入 `SnapshotStore` 與 GCS 上傳，避免重複付費轉錄。
- **`pr-policy` R4 合規**：在 `migrations/env.py` 註冊新 ORM 模型時以模組參考 tuple（如 `_REGISTERED_MODELS`）註冊，不使用 lint 略過註解（F401）。
- **雲端 IP 封鎖（`#44`）**：階段 4 實測若發現多數來源遭 403/429 擋下，須在切正式前先與使用者檢討對策（不硬切換）。

### 4. 不在本範圍（Out of Scope）
- 多人公開註冊、多人 `profiles`/`matches`/`events`/`changes_seen_at` 隔離與 `CURRENT_USER_ID` 全專案重構（v2）。
- 多人公開問答模型／配額（`ADR-052`）與多人 Telegram Webhook（`#29`）（v2）。
- 階段 6 觀察穩定前的本機 `rq`/`redis`/`launchd.py` 移除作業（保留退路）。

---

## 四、測試對象與策略

- **邊界 Mock 原則**：僅 mock 外部邊界（Google OIDC token 交換與簽章驗證、GCS 客戶端、Cloud Run Jobs HTTP API）；所有資料庫與 HTTP API 測試皆對真實 PostgreSQL 執行並以 `NoCommit` 交易回滾。
- **新增測試檔案**：
  - `backend/tests/test_auth_api.py`：未登入 `401`、非白名單 `403`、OAuth `state` CSRF 阻擋、有效白名單登入與 Cookie 續航、HMAC 簽章篡改／過期 Cookie 一律回 `401`（以 `hmac.compare_digest` 驗簽）與重登簽發新 Cookie（防 session fixation）、公開列表／詳情剝離個資且零呼叫 `GeminiEmbedder`、`VERCEL` 環境下阻擋 `local_owner`。
  - `backend/tests/test_storage.py`：`LocalSnapshotStore`（含路徑穿越防護）、`GcsSnapshotStore`（mock GCS client 的讀／寫／缺失轉 `FileNotFoundError`）、PDF 轉錄 sidecar 快取透過 `SnapshotStore` 讀寫。
  - `backend/tests/test_db_engine.py`：`build_engine` 依 `DATABASE_URL` 與 `CLOUD_SQL_INSTANCE` + `serverless` 模式正確組裝參數（`RefreshStrategy.LAZY`、`NullPool`）。
  - `backend/tests/test_pipeline_cloud_db.py`：`run_sources` 冪等寫入、短退避重試、`unreachable` 與斷路器處理、`finish_cloud_run` 統計正確、Cloud Run `score_soon()` 觸發呼叫。

---

## 五、完整檢查清單（依階段推進）

### 階段 0：ADR 與計畫檔
- [x] 同步 `main` 至最新、寫入 `docs/cloud-deploy-plan.md`、於 `docs/adr.md` 追加 `ADR-153`–`155` 並更新待決定 `#44` -> verify: `git status -sb && rg -n "ADR-15[345]" docs/adr.md`
  ```text
  ## docs/cloud-deploy-plan-adr
   M docs/adr.md
  ?? docs/cloud-deploy-plan.md
  747:### ADR-153 雲端背景工作與排程改用 Cloud Run Jobs + Cloud Scheduler，移除雲端 Redis／RQ（#44，使用者 2026-12-15 選 1B，修改 ADR-004、006，定案 ADR-118）
  752:### ADR-154 公開唯讀區＋Google OAuth（OIDC）白名單保護區＋極簡 `users` 表（#44，使用者 2026-12-15 選 2B＋範圍 1＋選項 A，取代 ADR-072）
  757:### ADR-155 原文快照改走 `core/storage/` 插座並存放於 GCS 台灣區（#44，使用者 2026-12-15 選 3 放台灣，補充 ADR-005）
  768:| 44 | 部署演進路線：v1 全部上雲已定案（ADR-145 Vercel、ADR-146 Cloud SQL、ADR-153 Cloud Run Jobs＋Scheduler、ADR-154 公開唯讀＋Google OAuth 白名單＋`users` 表、ADR-155 GCS 台灣快照）；剩下 v2 多人公開版的問答模型與配額（ADR-052） | v2 多人公開版前 |
  ```

### 階段 1：安全漏洞修補與公開／登入驗證
- [ ] 修補 `frontend/` 6 個 npm audit 漏洞（升 `react-router@8.5.4`、`shadcn@4.24.1`、`cross-spawn`）並掃描 `backend/` 依賴 -> verify: `cd frontend && npm audit && npm run build && cd ../backend && uvx pip-audit`
- [ ] 建立並套用 `users` 資料表遷移（保留擁有者 `id = 1` 並校準 sequence） -> verify: `cd backend && uv run alembic upgrade head && uv run alembic current`
- [ ] TDD 切片 1：保護區路由未登入回 `401`、非白名單回 `403`、fail-closed 與 `VERCEL` 防護 -> verify: `cd backend && uv run pytest tests/test_auth_api.py -k "protection or fail_closed"`
- [ ] TDD 切片 2：Google OAuth `state` 驗證、白名單登入寫入 `users.google_sub`、簽章 Cookie `/api/auth/me`、HMAC 竄改／過期負面測試與登出 -> verify: `cd backend && uv run pytest tests/test_auth_api.py -k "oauth or session"`
- [ ] TDD 切片 3：公開 `GET /api/scholarships` 與 `GET /api/scholarships/{id}` 剝離個資／鈴鐺且搜尋不呼叫 `GeminiEmbedder`；登入後恢復完整功能 -> verify: `cd backend && uv run pytest tests/test_auth_api.py tests/test_bell_db.py tests/test_settings_api.py tests/test_costs_api.py`
- [ ] 前端公開唯讀與登入切換 UI、重產 OpenAPI 型別、建置與桌面／手機 Playwright 截圖 -> verify: `cd frontend && npm run gen:api && npm run build && node scripts/screenshot.mjs --pr <PR編號> http://127.0.0.1:8000`
- [ ] 階段 1 全套件檢查全綠 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`

### 階段 2：926 MB 快照插座與 GCS 上傳
- [ ] 新增 `google-cloud-storage` 並以 TDD 實作 `SnapshotStore`（`LocalSnapshotStore`、`GcsSnapshotStore`） -> verify: `cd backend && uv run pytest tests/test_storage.py`
- [ ] 將 7 支快照模組（含 `documents/transcribe.py` sidecar 快取）改走 `SnapshotStore` -> verify: `cd backend && rg -n "SNAPSHOT_DIR" app/ && uv run pytest -q && uv run ruff check . && uv run mypy app`
- [ ] 實作並執行 `backend/scripts/sync_snapshots.py` 上傳 926 MB（5,694 檔）至 `asia-east1` 私有 GCS bucket 並驗證檔案總數與抽樣雜湊 -> verify: `cd backend && uv run python scripts/sync_snapshots.py --verify`

### 階段 3：Cloud SQL PostgreSQL 17 與 pgvector 0.8.5 測試
- [ ] 新增 `cloud-sql-python-connector[psycopg]` 並以 TDD 實作 `shared/db.py` 與 `migrations/env.py` 共用 `build_engine`（`RefreshStrategy.LAZY`、serverless 連線池） -> verify: `cd backend && uv run pytest tests/test_db_engine.py && uv run ruff check . && uv run mypy app`
- [ ] 確認 GCP 帳單預算警示已設定，建立 `asia-east1` Cloud SQL PG 17 測試庫並套用全部遷移 -> verify: `cd backend && uv run alembic upgrade head && uv run alembic current`
- [ ] 確認 Cloud SQL `pgvector` 版本（預期 `0.8.5`）並以假資料對 Cloud SQL 測試庫跑完整測試套件驗證向量寫入與 `cosine_distance()` -> verify: `cd backend && uv run pytest -q`

### 階段 4：Cloud Run Jobs、Cloud Scheduler 與資料庫追蹤
- [ ] 建立並套用 `run_sources` 資料表遷移 -> verify: `cd backend && uv run alembic upgrade head && uv run alembic current`
- [ ] TDD 實作 `pipeline/cloud.py`（`daily`、`score`、`run_sources` 追蹤、短退避重試、`finish_cloud_run`）與 `score_soon()` Cloud Run Jobs `:run` 觸發 -> verify: `cd backend && uv run pytest tests/test_pipeline_cloud_db.py && uv run ruff check . && uv run mypy app`
- [ ] 解除 Mac 綁定（可選 `online_check_url`、雲端日誌／斷路器文案）並建立 `backend/Dockerfile` -> verify: `docker build -t scholarship-worker ./backend`
- [ ] 部署 Cloud Run Jobs + Cloud Scheduler（`Asia/Taipei`）並以少數測試來源端對端實跑，記錄雲端 IP 403/429 阻擋率 -> verify: `gcloud run jobs execute scholarship-daily --region asia-east1 --wait`

### 階段 5：Vercel Staging 部署與端對端驗證
- [ ] 設定 `vercel.json` 與 API 入口、確認 Python Function 未壓縮體積 < 500 MB 並部署 Preview -> verify: `curl -sf https://<preview-url>/health && for p in /api/profile /api/matches /api/events /api/settings /api/costs; do curl -s -o /dev/null -w "$p:%{http_code}\n" "https://<preview-url>$p"; done`（預期 `200` 與全數 `401`）
- [ ] Preview 網址完成公開頁面自動化 Playwright 煙霧測試與人工端對端檢核（訪客公開瀏覽＋關鍵字搜尋、Google 白名單登入、修改假個資觸發 Cloud Run `score` Job、問答、設定、更新鈴鐺） -> verify: 貼上自動化煙霧腳本輸出並於階段 5 PR 內文記錄各項人工驗證結果

### 階段 6：ADR-001 更新、真實資料匯入與正式切換
- [ ] 開 PR 更新 `docs/adr.md`（`ADR-001` 限制條件）與 `AGENTS.md`（同步修 `ADR-146、147` → `ADR-145、146`）並確認 AI Studio 額度狀態 -> verify: `rg -n "ADR-145|ADR-001" AGENTS.md docs/adr.md`
- [ ] 停止本機 `launchd`、本機執行 `alembic upgrade head` 對齊版本後備份並以 `--no-owner --no-privileges --exclude-table=run_sources` 匯入全新空白 Cloud SQL 正式庫（或 `--data-only` 排除 `alembic_version` 與 `users`）、核對 `alembic current`／筆數／sequence 與 `users` 擁有者列、補跑增量 GCS 同步並正式切換 -> verify: `cd backend && uv run alembic current && curl -sf https://<prod-url>/health` 並確認首輪正式每日報告送達 Telegram
- [ ] 連續觀測 3–7 天穩定後，另開收尾 PR 移除閒置 `rq`/`redis`/`launchd.py`、更新架構圖與 `docs/progress.md` -> verify: `bash scripts/gen-docs.sh && cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`

---

## 六、Agent 自行決定

- **既有路由測試相容方式**：採 `APIRouter(dependencies=[Depends(require_admin)])` 與可選參數 `user: OptionalUser = None`，避免改動既有路由函式簽章而波及 7 支直接呼叫函式的單元測試。
- **Auth Fail-Closed 設計**：預設 `auth_mode="google"` 且在 `VERCEL` 環境下禁用 `local_owner`，防止漏設環境變數導致無認證上線。
- **PDF 轉錄快取納入 `SnapshotStore`**：將 `documents/transcribe.py` 的 `.transcribe-1.json` sidecar 檔與 `search/index.py` 一併改走 `SnapshotStore`，避免雲端重跑花費額外 Gemini 費用。
- **輕量化 Cloud Run Job 觸發**：`score_soon()` 直接以既有的 `google-auth` + `httpx` 呼叫 Cloud Run Jobs v2 `:run` REST API，不額外引入龐大的 `google-cloud-run` SDK，降低 Vercel Python bundle 體積。
- **Alembic 連線與無 lint 略過註解匯入**：`migrations/env.py` 複用 `shared/db.py` 的 `build_engine`，新模型以模組參考 tuple 註冊，遵守 `pr-policy` R4。
