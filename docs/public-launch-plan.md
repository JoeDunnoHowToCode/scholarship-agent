# 計畫：網站先公開，每日檢查與個人資料留在 Mac

2026-12-30 已公開（https://nomoneyfly.vercel.app ，站名「沒錢也要飛」）。

狀態：使用者 2026-12-26 核准。規劃 chat 請使用者「合併 #177，然後回『合併了，計畫可以』」，使用者合併後回覆原話：「好了」。（修改 `docs/cloud-deploy-plan.md` 的階段 3–6 順序與範圍）。

## 使用者的決定（2026-12-26）
- 「網站先公開，每日檢查先留在 Mac」
- 「個資留在 Mac，流量用 a，網址先用免費的」（a＝Vercel 內建 Web Analytics；免費網址＝`*.vercel.app`）
- 網站用 Vercel（ADR-145，2026-11-29；12-26 再確認過其他選擇）、資料庫用 Neon 新加坡（ADR-162）

## 設計

```
Mac（真實資料庫、每日檢查、工作台、個人資料）
  └─ 每日檢查收尾後 → scripts/publish_cloud.py：只送公開資料 → Neon scholar_prod
Vercel（網頁＋唯讀 API，新加坡）→ 讀 Neon；訪客搜不到的字寫進 Neon
  └─ 下次同步時把搜不到的字帶回 Mac 的紀錄頁
```

### 送什麼、不送什麼
| 表 | 送 | 處理 |
| --- | --- | --- |
| scholarships | 送 | 向量不送；`changes_seen_at`（使用者看過沒）清空 |
| cycles、requirements、scholarship_categories | 送 | 原樣 |
| sources | 送 | 內部欄位（錯誤訊息、審查備註、被擋原因、agent 編號）清空 |
| changes | 只送會通知的欄位 | 詳細頁的「變更紀錄」要用 |
| snapshots | 只送「官網抓不到」的來源最後看到的時間 | 檔案不送 |
| profiles、matches、events、llm_calls、agent_*、chunks、runs、breakers、users、app_settings | **不送** | 雲端只有空表 |

- 用「允許清單」：沒列在表裡的表與欄位一律不送；新增欄位時測試會提醒要決定送不送。
- 整批在一個交易裡換掉：訪客不會看到換到一半的資料；失敗就維持舊的。
- 筆數異常就停（例如可見筆數比上次少 20% 以上），寫進每日報告，要人工加 `--force`。
- 雲端連線網址放新檔 `backend/.env.cloud`（先加進 `.gitignore`），只有同步與雲端遷移會讀；不放進 `backend/.env`，因為不認得的欄位會讓背景工作停掉。

### 雲端的網站
- 不設 `SESSION_SECRET`、不設 Google 登入：保護區一律 401，登入入口 503（現有 fail-closed）。工作台只在 Mac 上用。
- 不設 `GOOGLE_API_KEY`：雲端沒有任何會花 AI 費用的路。
- 資料庫連線在 Vercel 上用 `NullPool`。
- **流量**：打開一次列表要從資料庫讀約 4.5 MB（12-26 實測），Neon 免費每月 5 GB 約 1,100 次就用完。兩個做法一起用：
  1. 列表查詢只讀需要的欄位（不整包讀 `extracted`）。
  2. 訪客的列表與詳細頁回應加 CDN 快取（例如 10 分鐘，過期先給舊的再更新）。搜尋字的回應不快取，搜不到的字才記得到。
- 流量統計：用 Vercel Web Analytics 的 script 標籤，不加套件；只在 Vercel 的正式網站載入。

### 不做
Cloud Run、Google 登入、GCS 讀取、網域、語意搜尋、收藏。每日檢查上雲端（原階段 4）之後再做。

## 步驟
### 段 1：程式（一個 worktree、一個 PR）
- [x] 同步只送允許清單的表與欄位；個人資料表在雲端是空的 -> verify: `cd backend && uv run pytest tests/test_publish_cloud_db.py -q`
  - `11 passed, 1 warning`（`test_sends_public_data_and_nothing_personal`、`test_every_table_and_column_has_been_decided`）
- [x] 同步失敗或筆數異常時，雲端維持原樣 -> verify: 同上
  - `11 passed, 1 warning`（同一檔；筆數、寫到一半失敗、版本不同、目標不是雲端各一個測試）
- [x] 搜不到的字帶回 Mac，不重複加總 -> verify: 同上
  - `11 passed, 1 warning`（同一檔）
- [x] 每日檢查收尾後自動同步；沒有 `.env.cloud` 就略過，不影響本機 -> verify: `uv run pytest tests/test_jobs*.py -q`
  - `3 passed, 1 warning`
- [x] 列表不再整包讀 `extracted`，回應內容不變；量測前後從資料庫讀的大小 -> verify: `uv run pytest tests/test_list*_db.py -q`
  - `4 passed, 1 warning`；400 筆假資料、沒有向量的雲端資料庫：列表 4,513,213 → 296,074 bytes，詳細頁 603,858 → 12,023 bytes，9 種請求的回應逐位元相同
- [x] 訪客回應有快取標頭；登入後與搜尋的回應沒有 -> verify: `uv run pytest tests/test_cache_headers*.py -q`
  - `4 passed, 1 warning`
- [x] `vercel.json`、`.vercelignore`；在 `VERCEL` 環境下不需要 Redis、Gemini、本機檔案也能啟動 -> verify: `VERCEL=1 uv run python -c "import app.main"`
  - `import-ok`；另有 `tests/test_vercel_env.py`：`2 passed`
- [x] 追加 ADR（修改 145、154、155、162 的上線順序與範圍）、更新部署計畫與進度 -> verify: `git diff --stat`
  - `docs/adr.md`（ADR-170）、`docs/cloud-deploy-plan.md`、`docs/progress.md`、`docs/public-launch-plan.md`
- [x] 全套後端、前端、ruff、mypy、CI
  - 後端 `824 passed`、規則檢查 `102 passed`、前端 `80 passed` 與 `86 pass`、`All checks passed!`、`no issues found in 152 source files`；PR #179 的 backend、frontend、ui、pr-policy 都是 pass

### 段 2：雲端資料庫（規劃 chat 執行，使用者只放一次連線網址）
- [ ] 建 `scholar_prod`、套用現有遷移 -> verify: `alembic current` 本機與雲端相同
- [ ] 同步試跑 → 正式同步 -> verify: 可見筆數相同；個人資料表 0 列；資料庫大小

### 段 3：Vercel 預覽網址（只有使用者看得到）
- [ ] 使用者匯入 GitHub 專案、放入 pooled 連線網址
- [ ] 每頁打得開、與本機內容一致；工作台網址顯示找不到；保護區 API 401；沒有「登入」「管理員」字樣 -> verify: 掃描腳本
- [ ] 手機與桌機截圖、開啟速度、Neon 用量

### 段 4：公開
- [ ] 使用者看過預覽，同意後才公開
- [ ] 公開後看 3 天：每日同步、Neon 流量、Vercel 用量、訪客錯誤

## 門檻
- 1 遷移：不新增；只把現有遷移套用到空的雲端資料庫。
- 5 花錢：Vercel Hobby、Neon 免費方案，預計 0 元；超量會暫停，不自動扣款。要升級先問。
- 6 套件：不新增。
- 8 架構：雲端只有公開唯讀資料、Mac 是唯一的真實資料庫；要一條新 ADR。

## 風險
- **Mac 沒開**：網站照常，資料停在上次同步。頁面本來就有「上次核對」日期。
- **Vercel 免費方案只准個人或非商業使用**：之後要放廣告或收費，要先升級或搬家。
- **AI 額度 1/1 16:00（台灣）才重置**：在那之前每天只更新申請期狀態，不會重新讀官網。
- **同步把錯的資料送上去**：先試跑、有筆數保護；雲端資料隨時可以從 Mac 重送。

## Agent 自行決定
- 同步方向固定 Mac → 雲端（只有搜不到的字反向），避免兩邊都改。
- 快取 10 分鐘：資料一天才變一次，10 分鐘足夠新。過期後最多再給 10 分鐘舊的，而且不跨過台灣的午夜（「開放中」「已截止」是後端算的）。
- 瀏覽器不留（`max-age=0`），只有 CDN 留：登入或登出後不會看到前一個身分的畫面。
- 目標資料庫裡只要有個人資料就拒絕同步：連線網址填錯、指到本機真實資料庫時不會刪到它。
- 同步比對用暫存表，只更新有變的列；同步失敗時每日報告多一行，不另外送通知。
- Vercel 的專案根目錄用 `backend/`，前端建置到 `backend/dist`。官方的 Services 寫法還是 Beta，所以不用。
