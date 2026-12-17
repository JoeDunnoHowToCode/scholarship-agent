# 全站 UI/UX 重新設計計畫（2026-12-16）

狀態：**已核准（2026-12-16）**，段 0–9 都做完，各段一個 PR，由使用者合併。

- 設計系統：`design-system/scholarship-agent/MASTER.md`（顏色、字體、元件規則、交付前檢查清單）
- 範例圖（畫布，僅擁有者可看）：<https://claude.ai/artifact/KkbHcWShs8CBAfjBFN7aFy>
- 相關決定：ADR-156–159（這個 PR 一起加進 `docs/adr.md`）
- 基準：`origin/main` 的 `a7a633d`（已含 ADR-154 的登入與公開／保護分流）

## 1. 為什麼做、要達成什麼

使用者 12-16 提出的問題：畫面雜亂、沒考慮使用體驗、看起來沒有特色（像 AI 做的）、資訊太多找不到重點、導覽與頁面分配不順、手機上不好用。

做完後要成立的事：

1. 訪客打開首頁，第一眼看到「夢想，從這裡啟航」的航線大圖，往下就是開放申請中的獎學金。
2. 每張獎學金卡片只回答四件事：去哪裡、叫什麼、拿多少、什麼時候截止（登入後多一件：適不適合我）。
3. 你登入後先看到「今天」：快截止的、最適合你的、有變更的。
4. 手機上用拇指就能在今天、獎學金、問答、通知之間切換。
5. 詳細頁不用切頁籤，一頁捲到底，最上面就有金額、截止日、怎麼申請與官方網站按鈕。
6. 淺色與深色模式都能正常閱讀。

## 2. 這次的決定（使用者 2026-12-16 選定）

| 主題 | 決定 | ADR |
| --- | --- | --- |
| 範圍 | 全部重新設計並實作 | 156、157 |
| 視覺方向 | C1「航線圖」：深綠、米白、赭紅；粗襯線中文標題；登機證卡片。比過 A 沉穩學術、B 現代清爽、C 溫暖人文、C2 地平線 | 156 |
| 使用者 | 訪客區與登入後工作台分開設計 | 157 |
| 工作台首頁 | 「今天」頁 | 157 |
| 導覽 | 今天、獎學金、問答、通知；手機底部分頁、桌機頂端；個人資料、設定、紀錄收進帳號選單 | 157（修改 ADR-106） |
| 詳細頁 | 拿掉頁籤，改成一頁捲動加跳轉鈕 | 158（取代 ADR-090） |
| 深色模式 | 淺色與深色都做，沿用跟隨系統設定的行為 | 156 |
| 字型 | Google Fonts 連結，不加 npm 套件 | 159 |
| 包含 | 新增「關於」頁、可改後端 API、重寫畫面文字 | 157 |
| 審核 | 使用者已核准設計系統方向與 4 張關鍵圖（訪客首頁、今天、登入後列表、詳細頁）；其餘頁面照 MASTER.md 延伸，在各 PR 的截圖裡審 | — |
| skill | ui-ux-pro-max 已裝成 plugin；產生器結果不合 C1 未採用，只沿用命名、變數寫法與檢查清單 | 156 |

## 3. 待決定（核准計畫時請一併選）

### 待決定 1：前端的行為要用什麼測試？（門檻 6：新增套件）

**問題**：前端現在沒有測試工具，這次要不要加、加哪一種？

**背景**：你的開發流程規定每個行為要先寫一個會失敗的測試（RED）再寫程式（GREEN）。後端有 pytest，但 `frontend/package.json` 沒有 `test` 指令，CI 的前端只跑 `npm run build`（型別檢查加建置）。這次幾乎全是前端，例如「訪客看不到適合度」「手機寬度出現底部分頁」這類行為，目前沒有辦法用指令重跑驗證。

名詞：
- **Vitest**：和 Vite 同一家的測試工具，在 Node 裡跑，不開瀏覽器。
- **Testing Library**：把 React 元件畫到假的頁面（jsdom）上，讓測試可以「找到按鈕、點下去、檢查文字」。
- **playwright-core**：操作真的 Chrome 的工具，專案已經裝了（截圖腳本在用）。

**現況**：`frontend/package.json` 的 `scripts` 只有 `dev`、`build`、`preview`、`gen:api`。

| 選項 | 改完後的樣子 | 做什麼 | 取捨 |
| --- | --- | --- | --- |
| A Vitest＋Testing Library | `devDependencies` 多 `vitest`、`@testing-library/react`、`@testing-library/user-event`、`jsdom` 四個；`scripts` 多 `"test": "vitest run"`；CI 多一步 `npm test` | 每個行為寫一個元件測試；只在網路這一層放假回應（在載入 `api/client.ts` 之前換掉全域 `fetch`） | 跑得快（幾秒）、不需要後端與資料庫；多四個依賴；假頁面不會真的排版，測不到「有沒有水平捲軸」「字有沒有被切掉」「手機寬度時版面有沒有換」；`api/client.ts` 在載入時就記住 `fetch`（11-08 個人資料事件的原因），假回應的設定順序寫錯會打到真的 API，若要更保險得再加 `msw`（第五個依賴） |
| B 用已有的 playwright-core 寫檢查腳本 | 不加套件；新增 `frontend/scripts/check-ui.mjs` 與 `"check:ui"` 指令；CI 要多啟動後端與前端才能跑 | 開真的 Chrome 到各頁檢查元素與版面；資料來自 CI 的種子資料庫，或用 `page.route` 在網路層放假回應 | 零新依賴；測得到真實排版、四種寬度、淺色與深色；要先啟動資料庫、後端、前端才能跑（約 1–2 分鐘一輪），RED／GREEN 的來回比較慢；`playwright-core` 只有操作瀏覽器的部分，沒有測試執行器與斷言，要自己用 Node 內建的 `node:test` 與 `assert` 組；測「存檔」這類會寫資料的行為時一定要用測試資料庫或 `page.route`，不可連到你的真實資料 |
| C 不加測試 | 維持現狀 | 只靠 `npm run build` 與截圖人工看 | 零成本；但這次的工作就沒有 RED／GREEN，等於放寬你的 Gate 2，要在每個 issue 的「檢查變更」寫明 |

問你自己：你比較在意測試跑得快、每次改都能跑（A），還是測到真實畫面（B）？A 與 B 也可以都要（行為用 A、版面用 B）。

**使用者 2026-12-16 選定：A 與 B 都要。** 行為用 Vitest＋Testing Library（`npm test`），版面用 playwright-core 的檢查腳本（`npm run check:ui`）。新增的開發用套件：`vitest`、`@testing-library/react`、`@testing-library/user-event`、`jsdom`；不加 `msw`，假回應用「載入 `api/client.ts` 之前換掉全域 `fetch`」的方式放在網路層。

分工：
- `npm test`：看得到什麼文字與按鈕、點了之後發生什麼、訪客與管理員的差別、送出的查詢參數。
- `npm run check:ui`：四種寬度有沒有水平捲軸、手機與桌機的版面切換、淺色與深色的對比、可點區域的大小。跑之前要先啟動資料庫、後端與已建置的前端，資料用種子資料庫，不連真實資料。

下面清單裡的指令都在 `frontend/` 目錄下執行。

### 待決定 2：訪客登入與「登入」的位置

**使用者 2026-12-16 選定：這次不做訪客登入；畫面上完全不出現「登入」**（原本選放頁尾，同日改為不讓訪客看到）。

查到的現況（`origin/main`）：只有一種登入。`auth_callback` 只放行 `ALLOWED_ADMIN_EMAILS` 白名單裡的 Google 帳號，其他人回 403 且不建立帳號；`users.role` 註解寫「admin 或 user」，但程式只會建立 `admin`。一般使用者帳號屬於 ADR-154 延後的 v2 多人版。

比過的選項：A 這次不做（選定）；B 只做收藏（要新資料表、開放一般人建立帳號）；C 完整多人版（每人評分與問答的 AI 費用、Telegram 綁定、隱私）。

後果：訪客導覽列只有「獎學金」「關於」，頁尾也沒有登入連結。管理員自己開 `/api/auth/login`（存成書籤）登入，登入後會回到 `/` 再轉到 `/today`。沒登入的人開 `/today`、`/ask` 這類工作台網址，看到的是和打錯網址一樣的「找不到這個頁面」，沒有登入按鈕（取代現在 `RequireAdmin` 的「需要管理員登入」卡片）。隱藏入口只是不讓訪客看到，不是防護；真正擋住別人的仍是白名單與後端的 `require_admin`，`/api/auth/login` 這個網址本身還是公開的。之後若做訪客登入，訪客會用同一套工作台外框，只是能看到的頁面較少，視覺不用重來。

## 4. 設計草圖

### 4.1 網址與頁面

| 網址 | 誰看得到 | 頁面 | 檔案（新＝新增） |
| --- | --- | --- | --- |
| `/` | 所有人 | 訪客首頁：航線大圖＋開放中的獎學金。管理員開這個網址會轉到 `/today` | `pages/Home.tsx`（新） |
| `/scholarships` | 所有人 | 獎學金列表（沒有大圖）。訪客：關鍵字搜尋；管理員：多適合度、有變更標記、依適合度排序 | `pages/ScholarshipList.tsx` |
| `/scholarships/:id` | 所有人 | 詳細頁。管理員多「你的適合度」與變更紀錄 | `pages/ScholarshipDetail.tsx` |
| `/about` | 所有人 | 關於：這個網站是什麼、資料怎麼來、怎麼核對 | `pages/About.tsx`（新） |
| `/today` | 管理員 | 今天 | `pages/Today.tsx`（新） |
| `/ask`、`/notifications` | 管理員 | 問答、通知 | 既有 |
| `/profile`、`/settings`、`/logs` | 管理員 | 個人資料、設定、紀錄（從帳號選單進入） | 既有 |

舊網址相容：詳細頁的 `?tab=score` 這類參數改成捲到對應區塊（`#fit`），Telegram 舊通知裡的連結不會壞。

### 4.2 外框

- `components/layout/VisitorShell.tsx`（新）：訪客導覽列＋頁尾。
- `components/layout/WorkspaceShell.tsx`（新）：深綠頂端導覽列（桌機顯示四個連結）、帳號選單、手機底部分頁。
- `App.tsx` 只留路由：依 `useAuth().isAdmin` 決定用哪個外框；`RequireAdmin` 保留守門的邏輯，沒通過時改顯示「找不到這個頁面」。
- 斷點一個：640px（Tailwind 的 `sm`）。以下是手機版面。

### 4.3 共用元件（新）

| 元件 | 檔案 | 用在哪裡 |
| --- | --- | --- |
| 登機證卡片 | `components/boarding-pass.tsx` | 首頁、列表、今天 |
| 適合度標籤 | `components/fit-chip.tsx` | 列表、今天、詳細頁 |
| 區塊卡片（標題＋分隔列） | `components/section-card.tsx` | 今天、詳細頁、設定、紀錄 |
| 原文引用 | `components/quote.tsx` | 詳細頁 |
| 航線大圖 | `components/route-map.tsx` | 首頁 |

`components/ui/` 的 shadcn 元件留著，只改樣式變數與少數 class；`tabs.tsx` 在詳細頁改完後若沒有其他頁使用就移除。

### 4.4 資料

| 畫面區塊 | 用哪支 API | 要不要改後端 |
| --- | --- | --- |
| 首頁、列表 | `GET /api/scholarships`（`open_only`、`q`、`country`、`degree`） | 不用 |
| 今天：快截止 | `GET /api/scholarships?open_only=true`，前端取截止日最近的 3 筆 | 先不改；若一次抓全部太慢（> 300 筆）再加 `limit` 與排序參數 |
| 今天：最適合你 | `GET /api/matches?limit=3` | 不用 |
| 今天：有變更 | `GET /api/events?limit=5` | 不用 |
| 列表：依適合度排序 | 列表資料已含分數（管理員）；前端排序 | 不用 |
| 卡片上的一句理由 | `MatchOut.failed`、`unclear` 轉成白話（`lib/labels.ts` 已有對照） | 不用 |
| 「台灣 → 國家」 | 列表資料的 `countries` | 不用 |

結論：**預期不需要改後端**。若實作時發現缺資料，照規則另開 issue 並列在「需要核准的項目」，不在 UI 的 PR 裡順手改。

### 4.5 邊界情況

- 獎學金有多個國家：顯示「台灣 → 歐洲多國」；一個國家顯示國名。
- 沒有截止日（`no_date_text`）：登機證右側顯示那段說明文字，不顯示「剩 N 天」。
- 已截止：不顯示在首頁；列表關掉「只看開放中」時，右側寫「已截止」，不用重點色。
- 名稱很長：最多兩行，超過用刪節號；詳細頁完整顯示。
- 今天頁三塊都沒有資料：各自顯示一句說明（例如「這幾天沒有快截止的」），不留空白卡片。
- 分數過期重算中（`scores_outdated`）：沿用現有提示，移到列表標題下方。
- 載不到 Google Fonts：退回系統字，版面不可跑掉（標題容器不寫死高度）。
- 登入中（`auth.isLoading`）：顯示骨架畫面，不閃一下訪客版再變工作台。

### 4.6 這次不做

- 訪客登入、多人註冊、訪客的個人化或收藏（使用者 12-16 選「這次不做」；ADR-052、ADR-154 的 v2 多人版仍延後）。
- 改評分、抽取、通知內容的邏輯；Telegram 訊息的格式。
- 動畫套件（GSAP 等）、頁面轉場動畫。
- 多語系（只有繁體中文）。
- 商標或圖示設計；品牌名維持文字「留學獎學金」。
- 手動切換深淺色的開關（維持跟隨系統）。
- 換掉 shadcn／Base UI／Tailwind（ADR-068 不變）。
- 列表的分頁或無限捲動。

## 5. 分段與 PR

每段一個 issue（標 `from-plan`）、一個 worktree 分支、一個 draft PR。

測試規則（`~/.claude/CLAUDE.md` 的 Gate 2，2026-12-16 更新）：

- 只測使用者看得到的行為，不測私有的小函式。
- 每個行為最多 1 個正常情況、1–2 個關鍵邊界、1 個錯誤情況。
- 只在外部邊界放假資料（網路）；不可把 `@/api/client`、`useAuth` 這類專案內的模組換成假的。
- 既有測試不整批重寫。

每個 PR 的內文除了範本的三段，還要有（`# Learning while building`）：

- 白話的測試摘要：3–5 點，說明新測試擋住哪些錯誤。
- 5 行以內的資料流程：`入口 -> 關鍵檔案:行號 -> 畫面上的結果`。
- 1 題概念確認題（30 秒能回想的，不擋合併）。
UI 的 PR 都要跑 `node scripts/screenshot.mjs --pr <PR編號> <網址>`，截 375 與 1440 兩種寬度、淺色與深色，並過 MASTER.md 第 10 節的清單。截圖不含個人資料（適合度理由、個人資料欄位用範例資料庫或遮住）。

| 段 | 內容 | 依賴 | 估計 |
| --- | --- | --- | --- |
| 0 | 測試工具：Vitest＋Testing Library 與 `check:ui` 腳本，接進 CI | — | 3 小時 |
| 1 | 顏色變數、字體、`components/ui` 樣式 | 0 | 3 小時 |
| 2 | 兩個外框、路由、導覽、找不到頁面的畫面 | 1 | 4 小時 |
| 3 | 登機證卡片＋訪客首頁（大圖）＋列表頁 | 2 | 6 小時 |
| 4 | 詳細頁改成單頁捲動 | 2 | 5 小時 |
| 5 | 今天頁 | 3 | 4 小時 |
| 6 | 問答、通知 | 2 | 3 小時 |
| 7 | 個人資料、設定、紀錄 | 2 | 3 小時 |
| 8 | 關於頁 | 2 | 2 小時 |
| 9 | 全站文字整理、清單總檢查、更新 `docs/progress.md` 與架構說明 | 3–8 | 2 小時 |

合計約 35 小時的實作時間。段 3–8 互不依賴，可以依你想先看到的順序做。

## 6. 行為清單

每一行：行為 → 驗證指令。行為用 `npm test`，版面用 `npm run check:ui`（待決定 1）；測試檔的位置寫在括號裡。打勾時要把指令輸出貼在下面。

### 段 0：測試工具

- [x] `npm test` 能跑前端行為測試，且有一個範例測試通過 -> verify: `npm test`
  ```
  2026-12-17 重跑（PR #92）：Test Files 12 passed (12)　Tests 63 passed (63)
  ```
- [x] `npm run check:ui` 能開 Chrome 檢查一個頁面在 375 與 1440 寬度沒有水平捲軸 -> verify: `npm run check:ui`
  ```
  2026-12-17 重跑：對 dist 用測試的假資料伺服器（自動選連接埠，沒碰 8000 的伺服器），`npm run check:ui -- <網址>`
  check:ui：檢查 1 個網址、4 種寬度，0 個問題
  ```
- [x] CI 會跑這兩個指令 -> verify: `gh run view --log | grep -n -E "npm test|check:ui"`
  ```
  2026-12-17 main 上最近一次 CI（run 50031662404）：
  Run npm test
  Run npm run check:ui -- http://127.0.0.1:8000/
  check:ui：檢查 1 個網址、4 種寬度，0 個問題
  ```

### 段 1：顏色、字體、基礎元件（`index.css`、`index.html`、`components/ui/*`）

issue #60。以下指令都在 `frontend/` 下執行；`test:scripts` 檢查的是建置結果，所以要先 `npm run build`。

- [x] 淺色與深色下，內文、次要文字、綠色文字、重點色文字、主要按鈕的字，對各自底色的對比都 ≥ 4.5 -> verify: `npm run build && npm run test:scripts`（`scripts/theme.test.mjs` 用真的 Chrome 對建置好的網頁跑 `check-ui.mjs` 的對比檢查；CI 的 `ui` 工作另外用 `npm run check:ui` 對真的伺服器再檢查一次）
  ```
  ok 4 - 設計系統的配色對比都足夠時沒有問題
  ok 5 - 文字顏色太淡時，淺色與深色各回報一次，並寫出是哪一組
  ok 6 - 顏色變數沒有定義時回報變數名稱
  ok 7 - 網站的配色在淺色與深色下，設計系統的 10 組文字對比都足夠
  ```
- [x] 新增的四個變數（`--brand-text`、`--highlight`、`--cta`、`--route`）在淺色與深色都有定義，`@theme inline` 有對應 -> verify: `npm run test:scripts`（同上第 7 項：少任何一個會回報「沒有定義」）
  ```
  紅燈時的輸出：深色：顏色變數 --route 沒有定義／--cta 沒有定義／--highlight 沒有定義／--brand-text 沒有定義（淺色相同）
  綠燈：ok 7
  ```
  這一段實際用到的樣式是 `bg-cta`（主要按鈕）與 `text-brand-text`、`bg-brand-text`（連結、進度條）。`bg-highlight`、`text-route` 還沒有元件使用，Tailwind 不會產生沒用到的樣式，留到段 2、段 3 第一次使用時驗證。
- [x] `index.html` 載入三套 Google Fonts，且移除 Geist -> verify: `grep -c "fonts.googleapis.com" index.html && ! grep -r -i "geist" package.json src/index.css`，加上 `npm run test:scripts`
  ```
  2
  ok 8 - 內文字體是 Noto Sans TC，載不到時退回系統的中文字體
  ```
- [x] 主要按鈕是膠囊形、高度 ≥ 44px、`--cta` 底白字 -> verify: `npm run test:scripts`（原本寫 `npm test`；改在真的 Chrome 量首頁的「搜尋」按鈕，因為假的頁面不套用樣式，只能比對 class 名稱）
  ```
  紅燈時的輸出：error: '高度只有 32px'
  綠燈：ok 9 - 主要按鈕是膠囊形、至少 44px 高、赭紅底白字
  ```
- [x] 既有七頁仍能建置，既有行為測試不變 -> verify: `npm run build && npm test`
  ```
  ✓ built in 206ms
  Test Files  1 passed (1)
       Tests  2 passed (2)
  ```

### 段 2：外框與導覽（`App.tsx`、`components/layout/*`）

issue #62。指令在 `frontend/` 下執行；`test:scripts` 要先 `npm run build`。

- [x] 訪客整頁（含頁尾）沒有任何連到 `/api/auth/login` 的連結或「登入」字樣 -> verify: `npm test`（`App.test.tsx`）
  ```
  紅燈：expected '留學獎學金獎學金管理員登入獎學金搜尋…' not to contain '登入'
  綠燈：✓ 訪客的畫面上沒有任何登入連結或「登入」字樣
  ```
  訪客導覽的「關於」移到段 8（那一頁還不存在）。
- [x] 管理員的導覽有獎學金、問答、通知，目前頁有 `aria-current="page"` -> verify: `npm test`
  ```
  紅燈：Unable to find role="navigation" and name "主要導覽"
  綠燈：✓ 管理員的導覽有獎學金、問答、通知，並標出目前在哪一頁
  ```
  「今天」移到段 5（那一頁還不存在）。
- [x] 帳號選單有個人資料、設定、紀錄、登出；按鈕有 `aria-label` -> verify: `npm test`
  ```
  紅燈：Unable to find role="button" and name "帳號選單"
  綠燈：✓ 管理員的帳號選單有個人資料、設定、紀錄與登出
  ```
- [x] 寬度 < 640px 時顯示底部分頁、不顯示頂端連結；≥ 640px 相反 -> verify: `npm run build && npm run test:scripts`（`scripts/shell.test.mjs`，真的 Chrome 與真的視窗寬度）
  ```
  紅燈：not ok 7 - 手機寬度：導覽在底部分頁，頂端不顯示導覽連結（expected: true, actual: false）
  綠燈：ok 7、ok 8 - 桌機寬度：導覽在頂端，沒有底部分頁
  ```
- [x] 管理員開 `/` 會轉到 `/today`；訪客開 `/` 留在首頁 -> verify: `npx vitest run src/pages/Today.test.tsx src/App.test.tsx`
  ```
  ✓ Today.test.tsx > 管理員開首頁會到「今天」，標題上面是台灣時間的日期與星期（斷言 currentUrl() 是 /today）
  ✓ App.test.tsx > 訪客開首頁看得到獎學金，但看不到分數與問答連結（訪客留在首頁）
  ```
- [x] 沒登入的人開工作台網址看到「找不到這個頁面」（和打錯網址相同、沒有登入按鈕），且沒有呼叫受保護的 API -> verify: `npm test`
  ```
  紅燈：Unable to find role="heading" and name "找不到這個頁面"（兩個測試）
  綠燈：✓ 沒登入的人開工作台網址，看到的是找不到頁面，也不會呼叫受保護的 API
        ✓ 打錯的網址也顯示找不到頁面
  ```
- [x] 登入狀態載入中顯示骨架，不先顯示訪客版 -> verify: `npm test`
  ```
  紅燈：expected <nav …> to be null
  綠燈：✓ 登入狀態還在載入時顯示載入畫面，不先顯示訪客的導覽
  ```
- [x] 手機底部分頁不蓋住頁面最後一項 -> verify: `npm run test:scripts`（原本寫看截圖；改成在 Chrome 量位置）
  ```
  第一次實作：頁尾底部在 736px，底部分頁從 735px 開始（分頁上邊的 1px 線沒算進去）
  修正後：ok 9 - 手機寬度：捲到最底時，底部分頁沒有蓋住頁面最後的內容
  ```

- [x] 訪客搜尋時畫面上不提到登入或管理員 -> verify: `npm test`
  ```
  紅燈：expected '留學獎學金獎學金獎學金搜尋清除…' not to contain '登入'
  綠燈：✓ 訪客搜尋時，畫面上也不會提到登入或管理員
  建置結果：grep -o '登入' dist/assets/*.js 為 0 筆；grep -o 'auth/login' 為 0 筆
  ```

全部：`npm test` 9 個通過、`npm run test:scripts` 12 個通過。

### 段 3：登機證卡片、首頁、列表（`components/boarding-pass.tsx`、`route-map.tsx`、`pages/Home.tsx`、`pages/ScholarshipList.tsx`）

issue #64。指令在 `frontend/` 下執行；`test:scripts` 要先 `npm run build`。

- [x] 卡片顯示「台灣 → 國名」；多個國家顯示「歐洲多國」 -> verify: `npm test`（`components/boarding-pass.test.tsx`）
- [x] 卡片顯示名稱、學位與機構、金額、截止日、剩幾天 -> verify: `npm test`
- [x] 沒有截止日時顯示說明文字，不顯示「剩 N 天」 -> verify: `npm test`
- [x] 訪客的卡片沒有適合度；管理員的卡片有適合度與待確認的項目 -> verify: `npm test`
- [x] 有未讀變更時，管理員的卡片有「有變更」文字標記 -> verify: `npm test`
  ```
  紅燈（空殼元件）：× 卡片寫出去哪裡、名稱、學位與機構、金額、截止日與剩幾天　等 5 個失敗
  綠燈：boarding-pass.test.tsx 6 個通過
  ```
- [x] 首頁大圖是 `aria-hidden` 的 SVG，標題是「夢想，從這裡啟航」的 `h1` -> verify: `npm test`（`pages/Home.test.tsx`）
- [x] 首頁搜尋送出後到 `/scholarships?q=…` -> verify: `npm test`
- [x] 首頁只列開放申請中的獎學金，依截止日由近到遠 -> verify: `npm test`
  ```
  紅燈：Home.test.tsx 4 個失敗（/ 還是列表頁）
  綠燈：4 個通過（多一個：舊的 /?open=1 這類網址轉到 /scholarships）
  ```
- [x] 列表的篩選鈕（只看開放中、學位）改變送出的查詢參數，選中的有 `aria-pressed="true"` -> verify: `npm test`（`pages/ScholarshipList.test.tsx`）
- [x] 管理員可以改成依截止日排序；訪客沒有這個選項 -> verify: `npm test`
- [x] 列表沒有結果、載入失敗時各有說明畫面 -> verify: `npm test`
  ```
  紅燈：ScholarshipList.test.tsx 5 個失敗（/scholarships 還不存在）
  綠燈：5 個通過
  ```
- [x] 手機寬度時卡片右側移到下方，四種寬度都沒有水平捲軸 -> verify: `npm run build && npm run test:scripts`（`scripts/home.test.mjs`，真的 Chrome）
- [x] `prefers-reduced-motion` 時航線不播動畫 -> verify: `npm run test:scripts`
  ```
  寫在實作之後，第一次就通過；暫時拿掉 reduced-motion 的樣式確認會失敗：
  not ok 10 - 航線載入時會畫出來；系統設定減少動態效果時不播（expected 'none'，actual 'draw-route'）
  還原後 ok。
  ```
- [x] 首頁大圖在 375、768、1440 三種寬度都不裁切城市名（截圖時發現 STOCKHOLM 被切掉後加的） -> verify: `npm run test:scripts`

- [x] 詳細頁與找不到頁面的「回列表」連到 `/scholarships`（自動審查指出的漏改） -> verify: `npm test`
  ```
  紅燈：AssertionError: expected '/' to be '/scholarships'
  ```
- [x] 管理員開舊的 `/?open=1` 這類網址，轉到列表頁時篩選條件還在（自動審查指出） -> verify: `npm test`
  ```
  紅燈：AssertionError: expected '/scholarships' to be '/scholarships?open=1&degree=master'
  ```

全部：`npm test` 26 個通過、`npm run test:scripts` 18 個通過。

### 段 4：詳細頁（`pages/ScholarshipDetail.tsx`、`components/section-card.tsx`、`quote.tsx`、`fold.tsx`、`lib/trip.ts`）

issue #66。指令在 `frontend/` 下執行；`test:scripts` 要先 `npm run build`。

- [x] 頁首有「台灣 → 國家」、名稱、機構與學位 -> verify: `npm test`（`pages/ScholarshipDetail.test.tsx`）
- [x] 摘要卡有金額、申請截止與剩幾天、怎麼申請、「前往官方網站」按鈕、上次核對日期；沒有日期時寫原因 -> verify: `npm test`
  ```
  紅燈：2 個失敗（Unable to find an element with the text: 台灣 → 法國）
  ```
- [x] 沒有頁籤；區塊依序是申請時間、補助內容、資格、要交的文件、原文出處 -> verify: `npm test`
- [x] 跳轉鈕點了會捲到對應區塊；舊網址 `?tab=score` 會捲到 `#fit` -> verify: `npm test`
- [x] 管理員看得到「你的適合度」與變更紀錄；訪客看不到；每一項用文字寫「符合」或「待確認」 -> verify: `npm test`
- [x] 已截止的申請期收在「過去的申請期（N）」；沒有要交的文件時有說明 -> verify: `npm test`
  ```
  紅燈：5 個失敗（內容還在頁籤裡）
  ```
- [x] 管理員打開有未讀變更的獎學金，仍會呼叫 `POST /api/scholarships/{id}/seen` 一次（釘住原有行為，第一次就通過） -> verify: `npm test`
- [x] 原文引用預設只顯示核對沒通過的與第一段，其餘收起 -> verify: `npm test`
  ```
  紅燈：2 個失敗（引用散在各項下面，各自收成「原文 ▸」）
  ```
- [x] 四種寬度都沒有水平捲軸；手機上可以按的東西至少 44px 高 -> verify: `npm run build && npm run test:scripts`（`scripts/detail.test.mjs`）
  ```
  紅燈：actual: [ '← 回列表' ]（「回列表」不到 44px）
  ```

全部：`npm test` 36 個通過、`npm run test:scripts` 20 個通過。

這一段的「Claude 自行決定」：

- 核對通過的原文集中到「原文出處」，不再跟在每一項下面；同一句支持好幾項時合成一段。核對沒通過的仍放在那一項旁邊（範例圖的做法；ADR-106 4 丙的「沒通過的直接顯示」不變）。缺點：想對照某一項的原文要往下捲。
- 說明的原文仍一律顯示（ADR-100），區塊標題改成「這是什麼獎學金」。
- 要交的文件不做範例圖上的勾選框：勾了不會存，重新整理就不見，會讓人誤會。
- 適合度放在最上面、整個寬度一塊，手機上不用捲到最後才看到；範例圖是放在右欄。
- `components/ui/tabs.tsx` 還有通知頁在用，先不移除。

### 段 5：今天頁（`pages/Today.tsx`）

- [x] 標題是「今天要處理的事」，上方顯示台灣時間的今天日期與星期 -> verify: `npm test`（`pages/Today.test`，固定時間）
  ```
  紅燈：× 管理員開首頁會到「今天」，標題上面是台灣時間的日期與星期（還沒有 /today）
  綠燈：✓（UTC 12-16 17:00 顯示 2026-12-17 · 星期四）
  ```
- [x] 「快截止」列出截止日最近的 3 筆開放中獎學金，含日期與剩幾天 -> verify: `npm test`（同上）
  ```
  紅燈：× 「快截止」列截止日最近的 3 筆；還沒開放的、有條件不符合的不列
  綠燈：✓
  ```
- [x] 「最適合你」列出適合度最高的 3 筆，含適合度與一句理由 -> verify: `npm test`（同上）
  ```
  紅燈：× 「最適合你」列還能申請的裡面適合度最高的 3 筆，各有一句理由
  綠燈：✓
  ```
- [x] 「有變更」列出最近 5 則通知，點了到對應的詳細頁 -> verify: `npm test`（同上）
  ```
  紅燈：× 「有變更」列最近 5 則和獎學金有關的通知，不列系統通知
  綠燈：✓
  ```
- [x] 三塊各自沒有資料時顯示一句說明 -> verify: `npm test`（同上）
  ```
  紅燈：× 沒有資料時每一塊都有說明
  綠燈：✓
  ```
- [x] 其中一支 API 失敗時，其他區塊照常顯示 -> verify: `npm test`（同上）
  ```
  紅燈：× 通知讀不到時，其他兩塊照常顯示
  綠燈：✓（npm test 全部：Tests 33 passed (33)）
  ```
- [x] 管理員開 `/` 轉到 `/today`，導覽第一個是「今天」；舊書籤 `/?open=1` 仍轉到列表（從段 2 移來） -> verify: `npm test`
- [x] 桌機兩欄、手機一欄，四種寬度沒有水平捲軸 -> verify: `npm run build && npm run test:scripts`（`scripts/today.test.mjs`）
  ```
  ✔ 四種寬度都沒有水平捲軸
  ✔ 桌機「有變更」在「快截止」右邊；手機三塊由上往下排
  ✔ 手機上每個連結都至少 44px 高
  ℹ tests 21  ℹ pass 21  ℹ fail 0
  ```

這一段的「Claude 自行決定」：

- 「快截止」和「最適合你」從同一份列表（`/api/scholarships`）挑，不用 `/api/matches`：那支沒有截止日，也可能包含已截止的。所以列表讀不到時，這兩塊會一起顯示錯誤；「有變更」不受影響。
- 「快截止」不列有條件不符合的：日期再近也不能申請，列出來只會占位子。
- 理由由程式依核對結果寫成固定的句子（「國籍待確認」），不用 AI 寫的理由：那些理由可能提到個人資料，而且要多一次 API 請求才拿得到。
- 「有變更」不列系統通知；那些留在通知頁。
- 範例圖標題下的「3 筆快截止，2 則新的變更」不做：下面的清單已經看得到，而且「快截止」最多就是 3 筆。
- 「看全部」放在每張卡片最下面，不放標題右邊：區塊卡片和段 4 共用，兩個 PR 才不會互相衝突。

### 段 6：問答、通知（`pages/Ask.tsx`、`pages/Notifications.tsx`）

- [x] 問答頁的輸入框、送出鈕、回答、引用來源套用新樣式，原有行為不變 -> verify: `npm test`（`pages/Ask.test`：送出問題後顯示回答與來源連結）
  ```
  紅燈：Unable to find a label with the text of: 想問什麼？（3 個測試）
  綠燈：✓ 送出問題後顯示回答與來源連結
        ✓ 點範例問題只填入輸入框，不會自動送出
        ✓ 沒有回答時說明原因，問題還留在輸入框裡
  ```
- [x] 通知依日期分組，每則有標題、變更內容、時間，點了到詳細頁（ADR-092） -> verify: `npm test`（`pages/Notifications.test`）
  ```
  紅燈：Unable to find role="region" and name "今天"；Unable to find role="button" and name "系統"
        expected '/notifications' to be '/scholarships/1'（改版時漏掉整則可點，補測試後修好）
  綠燈：✓ 依台灣日期分組…、✓ 點通知的內容也會到詳細頁…、✓ 可以只看系統通知…
  ```
- [x] 沒有通知時顯示說明 -> verify: `npm test`（同上）
  ```
  紅燈：Unable to find an element with the text: 還沒有通知。找到新的獎學金…
  綠燈：✓（npm test 全部：Tests 33 passed (33)）
  ```
- [x] 兩頁手機與桌機、淺色與深色 -> verify: `npm run build && npm run test:scripts`（`scripts/ask-notifications.test.mjs`），加上逐張看截圖
  ```
  ✔ 問答與通知頁在四種寬度都沒有水平捲軸
  ✔ 手機寬度：通知頁的按鈕與連結至少 44px 高
  ✔ 手機寬度：有回答時，長網址不會把頁面撐寬，連結至少 44px 高
  ℹ tests 21  ℹ pass 21  ℹ fail 0
  ```

這一段的「Claude 自行決定」：

- 通知只寫一個時間（產生的時間），不再分「送出於」「產生於」：兩個通常只差幾秒，分組也要有一個固定的依據。有沒有送出看旁邊的標籤。
- 通知的篩選從頁籤改成和列表頁一樣的篩選鈕；網址 `?kind=` 不變，舊書籤照樣能用。篩選鈕搬到 `components/chip.tsx` 共用。
- 出處的網址顯示成「網站＋路徑」的短寫法，連結不變。
- 截圖用假資料在建置好的網頁拍，不開真的後端：真的通知可能有個人資料，真的問答會花 AI 費用。

### 段 7：個人資料、設定、紀錄（`pages/Profile.tsx`、`Settings.tsx`、`Logs.tsx`）

- [x] 個人資料的每個欄位有看得到的標籤，錯誤訊息顯示在欄位旁 -> verify: `npm test`（`pages/Profile.test`）
  ```
  紅燈：Found a label with the text of: 想讀的學位（必填）, however no form control was found associated to that label
        expected null to be 'true'（沒選國籍時欄位沒有標成錯誤，會直接送出）
  綠燈：✓ 每個欄位都有看得到的標籤
        ✓ 沒選國籍就存檔：錯誤寫在國籍欄位，而且沒有送出
  ```
- [x] 個人資料存檔成功、失敗各有回饋；測試不可打到真的 API -> verify: `npm test`（同上，API 用假的）
  ```
  紅燈：Unable to find an accessible element with the role "status"
  綠燈：✓ 存檔成功時說已存檔，並提醒評分會重新計算
        ✓ 存檔失敗時說明原因，填好的內容還在（第一次就通過，釘住原有行為）
  ```
- [x] 設定頁的每個開關有文字說明目前狀態 -> verify: `npm test`（`pages/Settings.test`）
  ```
  紅燈：Unable to find role="listitem"；Unable to find role="region" and name "AI 自動暫停"；Unable to find role="alert"
  綠燈：✓ 每個網站的開關旁邊有文字寫目前狀態、✓ AI 暫停時…、✓ 設定存檔失敗時說明原因
        npm test 全部：Tests 33 passed (33)
  ```
- [x] 三頁在手機上沒有水平捲軸，按鈕、輸入框、開關至少 44px -> verify: `npm run build && npm run test:scripts`（`scripts/workspace-forms.test.mjs`）
  ```
  ✔ 個人資料、設定、紀錄頁在四種寬度都沒有水平捲軸
  ✔ 手機寬度：按鈕、連結、輸入框至少 44px 高；開關的點擊範圍也是
  ✔ 手機寬度：打開「看每一步」後，長網址不會把頁面撐寬
  ✔ 按開關旁邊的文字也會切換，而且只送出一次
  ℹ tests 22  ℹ pass 22  ℹ fail 0
  ```
- [x] 三頁的截圖不含個人資料的值 -> 截圖全部用虛構的資料拍（`owner@example.com`、「範例科系」），不開真的後端

這一段的「Claude 自行決定」：

- 紀錄頁沒有做成表格（計畫原本寫「表格可以橫向捲動」）：現在的內容是兩欄清單，手機上直接往下排就看得完，不用左右捲。
- 「適配度」改叫「適合度」，和卡片、詳細頁一致。
- 存檔後的句子不寫要等幾分鐘：沒有量過，不寫沒查證的數字。
- 個人資料寫「只存在這個網站的資料庫」，原本是「這台電腦」：之後上雲（ADR-146）這句話仍然正確。
- 沒選國籍時由網頁先擋下：原本會送到後端，再顯示一句英文加國碼的錯誤。
- 開關的深色配色在共用元件（`ui/switch.tsx`）改，列表頁的開關也會一起變清楚。

### 段 8：關於頁（`pages/About.tsx`）

- [x] `/about` 訪客可以開，有三段：這個網站是什麼、資料從哪裡來、怎麼核對 -> verify: `npm test`（`pages/About.test`）
  ```
  紅燈：Unable to find role="link" and name "關於"；Unable to find role="heading" and name "關於這個網站"
  綠燈：✓ 訪客從導覽打開「關於」，看到三段說明
        ✓ 「關於」沒有登入字樣，也不呼叫需要登入的 API
        npm test 全部：Tests 28 passed (28)
  ```
- [x] 四種寬度沒有水平捲軸，手機導覽連結至少 44px -> verify: `npm run build && npm run test:scripts`（`scripts/about.test.mjs`）
  ```
  ℹ tests 20  ℹ pass 20  ℹ fail 0
  ```
- [x] 文字由使用者審過（PR 內文貼全文） -> verify: PR 內文的「頁面全文」；合併代表審過
  ```
  gh pr view 77：state MERGED（2026-12-17T02:31:17Z），內文含「頁面全文」，合併者是使用者本人
  ```
- [x] 頁面沒有個人資料，也不寫「誰」做的以外的私人資訊 -> 全文只講網站、資料來源與核對方式，沒有寫是誰做的

這一段的「Claude 自行決定」：

- 「大約每週看一次」照程式寫（`pipeline/due.py`，2026-12-14 改過）；`docs/spec.md` 還寫每天，那份文件過時了，這個 PR 不改。
- 三關核對照 `scholarships/verify.py` 寫；之後做法改變時這頁也要改，所以在程式註解裡寫了對照的檔案。
- 用一欄文章的排版，不用卡片：這頁是拿來讀的，一行約 40 個字比較好讀。

### 段 9：文字與總檢查

- [x] 畫面上沒有開發用語（ADR 編號）；頁面與元件裡沒有寫死的顏色 -> verify: `npm test`（`src/design-rules.test.ts`，掃 `src/pages` 與 `src/components` 註解以外的地方）
  ```
  現在的程式本來就符合，所以這個測試一寫好就通過，沒有紅燈的提交。為了確認它真的會擋，暫時在 chip.tsx 加一行寫死色碼與 ADR 編號（沒有提交）：
  × 頁面與元件裡，註解以外的地方沒有 ADR 編號（訪客看不懂）
  × 頁面與元件裡沒有寫死的顏色，顏色一律用 index.css 的變數
  拿掉那一行後：Test Files  12 passed (12)　Tests  63 passed (63)
  ```
- [x] 每一頁手機上的連結與按鈕至少 44px；首頁搜尋框看得到焦點 -> verify: `npm run build && npm run test:scripts`（`scripts/all-pages.test.mjs`，訪客 5 頁、管理員 8 頁）
  ```
  紅燈：✖ 每一頁的站名連結（28px）、詳細頁「以上內容整理自」的連結（20px）；✖ 首頁的搜尋框用鍵盤選到時，外框看得出來
  綠燈：✔ 兩個都通過
  ```
- [x] 首頁搜尋框：點白色框的上緣也能開始打字 -> verify: `npm run build && npm run test:scripts`（`scripts/all-pages.test.mjs`）
  ```
  紅燈：✖ 首頁的搜尋框：點白色框的上緣也能開始打字　false !== true
  綠燈：ℹ tests 35  ℹ pass 35  ℹ fail 0
  ```
- [x] 段 4–8 合在一起後全部測試、型別、建置通過 -> verify: `npm run build && npm test && npm run test:scripts`；後端由 CI 執行（沒有改後端）
  ```
  12-17 段 4–8 合併進 main、再併進這個分支後重跑：
  Tests  63 passed (63)
  ℹ tests 35  ℹ pass 35  ℹ fail 0
  ```
- [x] MASTER.md 第 10 節的清單逐頁過一次，結果寫進 PR -> verify: PR 內文
- [x] `docs/progress.md` 與 `docs/ui-review-2.md` 的狀態更新 -> verify: `git diff --stat origin/main -- docs/`

這一段的「Claude 自行決定」：

- 分支先合進段 4–8 的五個 PR 再做，保持 draft；那五個合併後，這個 PR 的差異會只剩段 9 自己的部分。
- 刪掉 `ui/card.tsx`、`ui/tabs.tsx`：改版後沒人用。`ui/table.tsx`、`ui/separator.tsx` 在改版前就沒人用，這次不動。
- 逐頁檢查做成可以重跑的測試，之後新增頁面時把網址加進清單就會一起檢查。
- 12-17 合併後再檢查一次，補了兩件：首頁搜尋的輸入框只有 24px 高（白色框 60px），改成撐滿；`README.md` 的「網頁」那一行還是改版前的頁面清單，改成現在的。
- 12-17 Claude 審查指出：issue #78 寫「沒有 ADR 編號、沒有寫死色碼」要由 `npm test` 檢查，我原本只手動 `grep` 一次。補成 `src/design-rules.test.ts`。航線圖目前也沒有寫死色碼，所以測試沒有設例外。
- 12-17 發現但沒有改：`scripts/detail.test.mjs` 的「按跳轉鈕會捲到那一區」在 4 次完整執行裡失敗 1 次。頁面是在畫面更新後才捲動，測試按完立刻量位置，有時量得太早。改測試要使用者同意，所以只回報。

## 7. Claude 自行決定

| # | 決定 | 理由 |
| --- | --- | --- |
| 1 | 設計系統放在 `design-system/scholarship-agent/MASTER.md`，數值手寫 | skill 的慣例位置，之後的 session 用同一個 skill 找得到；產生器的結果不合 C1 |
| 2 | 管理員開 `/` 轉到 `/today`；訪客首頁與列表分成 `/` 與 `/scholarships` | 大圖只在首頁出現一次；管理員不需要每次看大圖 |
| 3 | 訪客的詳細頁不顯示「登入看適合度」的提示 | 訪客登入不了（白名單），提示只會造成誤會 |
| 4 | 只用一個斷點 640px | 版面主要靠 `flex-wrap` 自動換行，少一組要維護的規則 |
| 5 | 不用陰影、不加動畫套件 | 符合「簡潔」；少依賴 |
| 6 | 移除 `@fontsource-variable/geist` | 新設計沒有用到，少一個依賴 |
| 7 | 詳細頁舊的 `?tab=` 網址轉成錨點 | Telegram 舊通知裡的連結不能壞 |
| 8 | 「今天」先用現有三支 API 組合，不先加後端 | 現有資料足夠；真的太慢再另開 issue |
| 10 | 沒登入的人開工作台網址時顯示「找不到這個頁面」，不顯示登入按鈕；已登入但不在白名單的情況不會發生（後端不會幫他建立登入狀態） | 使用者 12-16 要求不讓訪客看到管理員登入；三種做法裡這個最簡單，不用新增網址或設定 |
| 9 | 範例圖留在畫布連結，不把畫布原始檔放進 repo | 那是畫布專用格式，放進 repo 沒有人能直接打開；數值以 MASTER.md 為準 |
| 11 | （段 1）連結、按鈕與標籤的 link 樣式、紀錄頁的進度條，從 `text-primary`／`bg-primary` 改用 `--brand-text`；開關的選中底色維持 `--primary` | 品牌色在深色模式仍是深綠，當文字用會看不見。開關在深色下靠圓點位置分辨，段 7 做設定頁時再看 |
| 12 | （段 1）所有按鈕改成膠囊形，預設尺寸從 32px 改成 44px；輸入框的高度這一段不動 | MASTER.md：可點的東西至少 44px。首頁的搜尋框（32px）暫時比按鈕矮，段 3 重做列表頁時一起處理 |
| 13 | （段 1）`scripts/theme.test.mjs` 自己開一個只在本機的小伺服器，提供 `dist/` 與假的 `/api` 回應；`scripts/screenshot.mjs` 每個網址多拍深色版 | 對建置結果的檢查不需要真的後端與資料；設計系統要求淺色與深色都看過 |
| 14 | （段 2）導覽的「今天」與「管理員開 `/` 轉到 `/today`」移到段 5；訪客導覽的「關於」移到段 8；`/` 在段 3 之前仍是獎學金列表 | 那兩頁還不存在，先放連結會連到找不到的頁面 |
| 15 | （段 2）拿掉 `RequireAdmin`，改成工作台的路由只在管理員登入後才註冊 | 沒登入時自然落到「找不到這個頁面」，頁面不會被畫出來、不會呼叫受保護的 API；比保留一個守門元件少程式 |
| 16 | （段 2）手機與桌機的導覽用 `lib/use-is-phone.ts`（看視窗寬度）決定畫哪一個，不是兩個都畫再用樣式藏起來 | 畫面上同一時間只有一組導覽連結，螢幕閱讀器與測試都不會看到重複的「問答」「通知」 |
| 17 | （段 2）訪客搜尋後不再顯示「語意搜尋與個人化評分僅供管理員登入使用」那段說明 | 使用者 12-16：不要在前端留下讓人知道有管理員登入的痕跡。建置出來的檔案裡已沒有「登入」兩個字，也沒有 `/api/auth/login` |
| 18 | （段 2 之後）工作台頁面的程式留在同一個 JS 檔，不拆出去 | 使用者 12-16 選 A：擋人的是後端的白名單與 `require_admin`，拆檔不值得花時間 |
| 19 | （段 3）卡片的截止日取自 `deadline_line` 那一行字（拆出日期與狀態），不用 `next_deadline` | `deadline_line` 已照官網的時區算好日期；`next_deadline` 是 UTC 時刻，換成台灣日期可能和官網寫的差一天。缺點：前端依賴後端那一行字的格式，格式對不上時整行原樣顯示 |
| 20 | （段 3）國家維持下拉選單；「只看開放中」與學位改成按鈕 | 國家數量多，排成按鈕會佔好幾行 |
| 21 | （段 3）管理員的排序是「依適合度」（預設，照原本的分組）與「依截止日」，選擇存在網址的 `sort` | 原本就是依適合度分組排，新增的只有依截止日 |
| 22 | （段 3）管理員開 `/` 暫時轉到 `/scholarships` | 「今天」頁在段 5，到時改轉到 `/today` |
| 23 | （段 3）首頁最多列 6 筆開放中的獎學金，其餘用連結到列表頁 | 首頁的重點是大圖與搜尋；真實資料有多少筆開放中還沒查 |
| 24 | （段 3）首頁說明文字寫「都附官方網頁的原文可以對照」，沒有照範例圖寫「每天整理」「都核對過」 | 那兩句我無法證實；全站文字在段 9 整理 |
| 25 | （段 3）大圖用完整顯示（不裁切）加上超出圖外的經緯線 | 原本的裁切方式在某些寬度會切掉城市名 |
| 26 | （段 3）版面與動畫的檢查放在 `npm run test:scripts`，不是計畫寫的 `npm test` 與看截圖 | 假的頁面不會排版，也不知道系統的動畫偏好 |

## 8. 還沒查證的事

- 12 張關鍵範例圖我只照原始碼推算過版面，沒有實際看過畫面；實作時以瀏覽器截圖為準。
- 列表一次回傳全部獎學金時，「今天」頁抓整份列表只為了取 3 筆，速度還沒量過。
- 列表資料裡管理員的分數欄位名稱與「一句理由」能不能直接組出來，實作段 3 時先確認，不夠就另開 issue。
- Google Fonts 的中文字型在手機網路下的載入時間還沒量過；若標題明顯閃動，再評估只載入用到的字（`&text=`）。
