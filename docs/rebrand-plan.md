# 計畫：站名改為「沒錢也要飛」，調整卡片資訊、排序與篩選

狀態：使用者 2026-12-28 核准（issue #182），原話：「可以B」（回答「計畫可以，A 或 B」；B＝搜尋也比對短名）。

一句話：網站換名字；卡片改用看得懂的英文短名，並寫清楚「補助到什麼程度」；列表可以依補助額度、最新收錄排序，也多三種快速篩選。

## 使用者的決定（2026-12-28）
- 站名「沒錢也要飛」，英文副標 FIND SCHOLARSHIP。路由與網域不變。
- **1A**：卡片用人工寫的英文短名（例：#70 → Public Health in Disasters (PHID)）。新獎學金補寫前顯示原名，不截斷。原名放內頁。寫成 ADR-171。
- **2**：大圖寫 `TPE → WORLDWIDE`（主對話的理解，已告知使用者、使用者沒有反對）；網站描述不寫「不限歐英」，不提地區。
- **3C**：排序與快速篩選只放列表頁。首頁維持 6 張，「依截止日排序」文字不動。
- **4B**：查不到金額的寫「金額請看官網」（不用「金額依資格核定」）。
- 手機搜尋提示：「輸入國家、科系或英文校名」；桌機：「輸入國家、科系或英文校名（例：德國、資工）」。
- 卡片名稱下只留提供單位那一行（學位改成膠囊）；刪掉「只限這所學校・校名」「只限這個學程・學程名」那一行。
- 新增標籤「學費全免」。
- 站名測試，原話：「檢查站名的測試現在是測什麼？只檢查站名對不對沒必要吧」，之後對處理方式回「可以」。
- 平行，原話：「可以，這些可以平行做吧？」
- 搜尋也比對短名：卡片上看得到的字都要搜得到。原話：「可以B」。

## 不能動的東西
- 深綠與米白的點陣底色、襯線標題字、等寬字、配色 token（`index.css` 裡的顏色變數）。
- 搜尋按鈕的外觀與配色。
- 卡片邊框：不加陰影、不加新的虛線；現有的票根虛線保留。
- 地圖背景、航線動畫、暫停鈕。
- 新元件只沿用 `Chip`、`Badge`、`Button` 與現有變數。

每個前端段落都有兩項驗收守住這些：(1) `git diff --exit-code` 證明共用元件的檔案一個字都沒改；(2) 先在還沒改的程式上寫好「computed style（瀏覽器實際算出來的樣式）」測試並確認通過，改完再跑一次仍要通過。

## 怎麼分段、哪些可以同時做
一段＝一個 issue＝一個 worktree＝一個 PR。

```
第一波（同時）        A 品牌文案（前端）    B API 欄位（後端＋schema.d.ts）    資料準備（主對話，不進 PR）
                                              │ 合併
第二波（B 合併後同時）                         ├─ C 卡片與內頁
                                              └─ D 排序、篩選、空狀態
最後                  寫入人工資料 → 同步到雲端 → 部署
```

| 段 | 主要檔案 | 和別段重疊 |
| --- | --- | --- |
| A | `index.html`、新檔 `lib/site.ts`、`App.tsx`、`VisitorShell.tsx`、`WorkspaceShell.tsx`、`Home.tsx`、`MASTER.md` 第 1、3 節 | `ScholarshipDetail.tsx` 的分頁標題那一行（C 也會改） |
| B | `amounts.py`、`manual.py`、`api.py`、`apply_manual.py`、`schema.d.ts`、兩個前端測試檔的範例資料 | 開著的 draft PR #167 也改 `manual.py`、`apply_manual.py`、`test_manual_fields_db.py` |
| C | `boarding-pass.tsx`、`ScholarshipDetail.tsx`、新檔 `lib/funding.ts`、`copy-link.tsx`、`MASTER.md` 第 5 節 | `ScholarshipList.test.tsx`（D 也會改） |
| D | `ScholarshipList.tsx`、新檔 `lib/regions.ts` | `ScholarshipList.test.tsx`（C 也會改） |

後合併的那一段先更新分支、解掉衝突再請使用者合併。`docs/progress.md` 只由最後合併的一段更新，避免四段都改同一行。

## 設計

### A 品牌文案
- **站名只寫在一個地方**：`frontend/src/lib/site.ts` 放站名、副標、首頁標題。`App.tsx`、`ScholarshipDetail.tsx`、兩個外框都從這裡拿。`index.html` 是靜態檔，不能 import，所以首頁標題會在那裡再寫一次，旁邊加註解提醒。
- **左上角**：副標放在站名下方，12px 等寬字，導覽列維持 64px 高。放旁邊的話，360–375px 會擠出右側留白。訪客與工作台共用同一個小元件。
- **分頁標題**：首頁 `沒錢也要飛｜Find Scholarship 留學獎學金整理`；其他頁 `<頁面名稱> · 沒錢也要飛`。
- **分享預覽**：加 `description` 與 `og:title`、`og:description`、`og:type`、`og:site_name`、`og:locale`（`zh_TW`）。描述用：「留學獎學金整理：收錄全額津貼與部分學費減免，寫清楚金額、申請門檻與截止日。」沒有網域，所以不寫 `og:url`、`og:image`。
- **頁尾** `ShellFooter`：加品牌名，保留「頁面上的時間都是台灣時間。」。「關於」頁內文不動（目前資料確實都和歐洲有關）。
- **大圖**：小字 `TPE → WORLDWIDE`；大標「別等存夠錢，才開始看世界。」固定在逗號後換行。
- **大標字級**：`clamp(38px, 8vw, 96px)` 改成 `clamp(38px, 8vw, 84px)`，地圖不動。實測見「核對結果」第 2 點。
- **搜尋框下的小字**：「收錄全額津貼與部分減免・標註截止期限與申請門檻」，米白淡色、對比 ≥ 4.5。手機 12px、桌機 14px；360px 寬時 14px 會變成兩行。
- **搜尋提示字**：手機的提示字 14px，輸入的字維持 16px。360px 寬時輸入框只有 174px，16px 的 12 個字要 192px，放不下。手機與桌機文字不同，用現有的 `useIsPhone`。列表頁自己的搜尋提示不改。

### B API 多三個欄位（不改資料表、不加套件）

| 欄位 | 內容 | 哪裡有 |
| --- | --- | --- |
| `short_name` | 人工短名；沒有就是 `null`，前端改用 `name` | 列表、詳細頁 |
| `funding_level` | 補助程度，六種之一（見下表） | 列表、詳細頁 |
| `listed_at` | 收錄時間＝`sources.created_at`；已在雲端同步的允許清單裡 | 只有列表 |

`short_name` 和人工的 `funding_level` 存在現有的 `extracted["manual"]`，格式和其他人工欄位一樣：

```json
{"id": 70, "manual": {"short_name": {"value": "Public Health in Disasters (PHID)", "evidence": [], "at": "2026-12-28"}}}
```

- `manual.py`：`OTHER_FIELDS` 加這兩個欄位（短名不可以是空字串，`funding_level` 只收六種值），`LABELS` 加中文名稱。
- `apply_manual.py`：`current()` 也要認得這兩個欄位，否則報告的「改前」永遠是空的。
- **搜尋也比對短名**：`api.py` 的 `keyword_ranking` 除了原名、提供單位、領域，再加短名；短名裡有的和原名裡有的一樣排前面。比對在資料庫裡做，不多下載資料。例：搜「PHID」找得到 #70。管理員的語意搜尋不變。
- 重抽時由現有的 `carry_over` 沿用。`evidence` 是空清單的一律沿用；有引用的，官網刪掉那句話時，人工值會拿掉並寫進每日報告。

**`funding_level` 怎麼算**：人工值優先；沒有就由程式算。只看「核對通過、屬於這一筆、不是只給歐盟」的金額（沿用 `amounts.own`、`amounts.eu_only`），由上往下，第一個符合的就是答案：

| 值 | 條件 | 例子 | 目前筆數 |
| --- | --- | --- | --- |
| `full_living` | 有生活津貼金額，而且學費「明確全免」 | 每月 1,400 EUR＋學費 100% | 84 |
| `living` | 有生活津貼金額，學費沒核對到明確全免 | 只有每月 992 EUR | 74 |
| `tuition_full` | 沒有生活津貼，學費「明確全免」 | 學費減免 100% | 28 |
| `amount` | 卡片會顯示單一金額 | 第一年 500 GBP | 88 |
| `partial` | 卡片會顯示百分比或範圍 | 學費減免 50%；2,000–5,000 EUR | 67 |
| `unknown` | 沒有可用的金額 | | 49 |

「明確全免」：學費的每一筆都是 100%，沒有範圍、不是只有第一年、也沒有別的學費金額。筆數是 2026-12-28 對訪客看得到的 390 筆試算的（唯讀），合計 390。

**流量**（ADR-170，雲端每月有限）：
- `card_columns` 與 `card_extracted` 要一起加，否則列表的值會和詳細頁不同。
- `listed_at` 用同一次查詢帶出來，不可以每張卡再查一次；`load_only` 與 `raiseload` 保留。

資料流：`GET /api/scholarships` → `api.py` 的 `card_columns` → `card_extracted` → `to_row` → `funding_level`、`short_name`、`listed_at`。

### C 卡片與內頁
- **標題**：`short_name ?? name`，拿掉 `line-clamp-2`（不截斷）。名稱下只留提供單位。
- **膠囊**（用 `Badge`）：學位、`限該校`、`限該學程`、`可帶去多所學校`。原本的獎學金類型、資料過舊、已封存、管理員的待確認項目都保留。資料沒有「短期交換」，不做。
- **補助那一行一定有字**。卡片與內頁共用 `lib/funding.ts`，規則如下，同一件事不寫兩次：

| `funding_level` | 有金額數字 | 沒有金額數字 |
| --- | --- | --- |
| `full_living` | 大字金額＋標籤「全額含生活費」 | 大字「全額含生活費」 |
| `living` | 大字金額 | 大字「有生活津貼，金額請看官網」 |
| `tuition_full` | 大字金額＋標籤「學費全免」 | 大字「學費全免」（取代「學費減免 100%」） |
| `amount` | 大字金額 | 不會發生 |
| `partial` | 大字金額範圍 | 大字「部分學費減免（50%）」「部分學費減免（第一年 50%）」「部分學費減免（50–100%）」 |
| `unknown` | 只有給歐盟的金額時照舊顯示（issue #170；目前 0 筆） | 大字「金額請看官網」 |

有一筆（#13586）會暫時寫成「部分學費減免（100%）」：它的學費有 100% 也有別的條件。它在資料準備的 12 筆裡，補了人工值就會正確。

- **2026-12-29 修改（issue #186，使用者看過截圖後選 1A、2A）**：下面的「署名」拿掉；「複製連結」改成有外框與文字的「分享」鈕（`share-button.tsx`），先開內建的分享選單，不支援時才複製網址。卡片上的分享鈕放在右下角（使用者同日再次看過後指定）。下面兩項與驗收裡的署名、複製鈕，以這一項為準。
- **署名**：右下角 12px 小字「沒錢也要飛」，用 `text-muted-foreground`。這是設計系統裡最淡、對比仍合格的顏色（淺色 6.71、深色 6.92），所以不需要例外。路線、標題、補助、截止日、倒數、署名都在同一個 `<article>` 裡，截圖才完整。
- **複製連結**：一個元件 `copy-link.tsx`，卡片與內頁共用。
  - 44×44px，lucide 圖示，有 `aria-label`；複製 `origin + /scholarships/<id>`。
  - 卡片整張可點，所以按鈕要阻止冒泡，按了不會換頁。
  - 成功時顯示「已複製」約 1.8 秒，並用 `role="status"` 讓螢幕閱讀器唸出來。
  - Clipboard API 不能用時，退回舊方法（`document.execCommand("copy")`）；再失敗就提示「複製失敗，請從網址列複製」。
- **內頁**：短名當 h1；和原名不同時，下面列完整原名。膠囊、補助文字和卡片一致，分頁標題用短名。
- 返回列表保留狀態的功能已經有了，只補測試。
- 更新 `MASTER.md` 第 5 節「登機證卡片」那一列。

### D 排序、篩選、空狀態（只動列表頁）
已經有、沿用不重做：網址同步篩選、返回保留狀態、清除所有篩選、0 筆時列出其他條件。

**排序**（網址 `sort=`；預設值不寫進網址）：

| 選項 | 網址 | 誰看得到 | 規則 |
| --- | --- | --- | --- |
| 即將截止 | `deadline` | 所有人；訪客沒搜尋時的預設 | 剩越少越前；沒有截止日與已截止的在後 |
| 補助額度 | `funding` | 所有人 | `full_living`＝`living` > `tuition_full` > `amount` > `partial` > `unknown`；同級依截止日 |
| 最新收錄 | `newest` | 所有人 | `listed_at` 新到舊；同一個台灣日期依截止日；沒有值的最後 |
| 相關程度 | 不寫 | 有搜尋字時才出現，而且是預設 | 維持後端給的順序 |
| 依適合度 | 不寫 | 只有管理員，沒搜尋時的預設 | 和現在一樣 |

- 不換算幣別：每月、總額、第一年不能直接比大小。
- `sort=deadline` 的舊網址照樣能用。看不懂、或目前不適用的值，當成預設。
- 分組標題（30 天內截止…）只在依截止日時出現；管理員依適合度時的分組照舊。

**快速篩選**（用 `Chip`，都存進網址；和學位、搜尋取交集；在前端篩，不多打 API）：

| 按鈕 | 網址 | 規則 |
| --- | --- | --- |
| 全額含生活費 | `full=1` | 只算 `full_living` |
| 30 天內截止 | `soon=1` | 含今天與第 30 天，台灣日期，和 `daysLeft` 同一套算法 |
| 地區 | `region=europe`、`region=uk` | 由全部資料動態產生，沒有資料的地區不出現 |

- 地區：英國（`GB`）獨立，其他歐洲國家算歐洲。國碼清單放 `lib/regions.ts`，和後端 `discovery/candidates.py` 的 `EUROPE` 一致，之後加其他洲就加在這裡。
- 一筆只要有歐洲或英國，就不另外算別的洲：37 筆歐洲學程有美洲、亞洲等夥伴國。所以現在只會出現「歐洲」「英國」。同時有英國和歐洲國家的（19 筆），兩邊都算。
- 沒寫國家的（4 筆）不屬於任何地區。
- 「共 N 筆」、分組標題的筆數、分批顯示，都用篩過的數字。
- **空狀態**：標題「這條航線暫時沒人出錢，換個關鍵字試試？」，按鈕「清除篩選條件」，保留原本的出路連結與例子。後端有資料、但被快速篩選篩到 0 筆時，也要出現。
- **2026-12-29 調整（使用者選 B，issue #187）**：按鈕全混在一起、「歐洲」「英國」並排看不懂，所以改成每一類一個選單：地點、學位、補助、截止、適用範圍，排序另外一個。規則不變，差別是：
  - 「地點」合併留學國家與地區：英國（`country=GB`）、歐洲其他國家（全部）（`region=europe`）、各個國家；一次選一個。沒有 `region=uk`。
  - 「截止」裡有只看開放中、30 天內截止、日期範圍、顯示已封存。
- **手機**：篩選列整齊換行，不做橫向捲動，這樣不會有藏起來的選項。按鈕 44px。

### 資料準備（主對話做，不進 PR、不用 Gemini）
1. 390 筆英文短名。學程類要含學程名，因為卡片不再另外寫。
2. 讀原文補人工的 `funding_level`：只有生活費的 73 筆、沒有金額的 49 筆、學費 100% 但有條件的 12 筆，另加 #13434。生活費有寫但沒寫金額的（例如 LSE PhD Studentships）放不進金額清單，所以才需要人工值。
3. 先寫成 `apply_manual.py` 的修正檔。**試跑要用 B 的程式**：現在的程式不認得這兩個欄位，會回報「不能人工指定的欄位」。可以在 B 的 worktree 試跑（預設只讀不寫）。

## 不做
- 分享到 LINE、Facebook 的單筆預覽（要後端產生）。
- 中文校名搜尋。
- 全球資料、換地圖航線、幣別換算、網域、資料表變更。
- 「今天」頁、「同校的其他獎學金」、Telegram、問答：照舊用原名。

## 核對結果：和原始說明不同的地方
2026-12-28 對程式、真實資料庫（唯讀）與瀏覽器核對：

1. **`full_living` 也要「明確全免」**。原說明只要「有生活津貼而且學費 100%」，共 85 筆；其中 #13434 的學費不是明確全免，標「全額」會誤導人，所以算 `living`，變成 84 與 74。
2. **96px 大標沒有蓋到 PARIS 這個字**。1280 與 1440 寬、加上搜尋框下的小字後，大標和 PARIS 還差 15px，但會壓到巴黎的圓點 4px。改成 84px 後，離字 43px、離圓點 23px。360–768 寬照現在的字級，兩行都放得下、沒有蓋到城市名。
3. **`apply_manual.py` 也要改**，而且寫入前 `main` 必須先有 B 的程式（見風險 2）。
4. **「有生活津貼、但官網沒寫數字」原說明沒有文案**，補上「有生活津貼，金額請看官網」。
5. **快取最久是 20 分鐘**：10 分鐘新的，過期後最多再給 10 分鐘舊的（ADR-170 的實作）。
6. 其他數字都對得上：390 筆可見、`listed_at` 都有值、只有生活費 73、學費 100% 沒生活費 40（28＋12）、沒有金額 49、有夥伴國 37。

## 步驟
每段開工前：`cd frontend && npm ci`。`scripts/*.test.mjs` 是用建置好的網頁測，所以指令裡都先 `npm run build`。

B 段先建自己的測試資料庫（把 `<N>` 換成 issue 編號），之後同一個終端機的後端指令都會用它：

```bash
docker exec scholarship-agent-postgres-1 createdb -U scholar scholar_t<N>
export DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:5432/scholar_t<N>
cd backend && uv run alembic upgrade head && uv run python -m app.features.sources.seed && uv run python scripts/ci_sample_data.py
```

B 合併後刪掉自己建的測試資料庫：`docker exec scholarship-agent-postgres-1 dropdb -U scholar scholar_t<N>`。

A、C、D 的測試用假的後端，不碰資料庫；要看真的畫面時，後端也只連自己的 `scholar_t<N>`。

### 段 A：品牌文案
- [ ] 改之前先補「外觀沒變」的測試：搜尋按鈕、大圖底色、大標字體的 computed style，在還沒改的程式上就通過 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 每一頁的分頁標題都有頁面名稱，而且只有一個 `<title>` -> verify: `cd frontend && npm run build && node --test scripts/a11y.test.mjs`
- [ ] 從列表進詳細頁再返回，分頁標題的頁面名稱跟著換 -> verify: `cd frontend && npm run build && node --test scripts/a11y.test.mjs`
- [ ] 建置後的首頁有不是空的 description 與五個 og 標籤，沒有 `og:url`、`og:image` -> verify: `cd frontend && npm run build && node --test scripts/a11y.test.mjs`
- [ ] 程式裡沒有殘留的舊站名（`FIND SCHOLARSHIP` 副標與首頁標題除外） -> verify: `! grep -rn "· Find Scholarship" frontend/src frontend/scripts frontend/index.html`
- [ ] 首頁只有一個 h1、大圖是裝飾、大標下方沒有說明句、有搜尋框 -> verify: `cd frontend && npx vitest run src/pages/Home.test.tsx && npm run build && node --test scripts/home.test.mjs`
- [ ] 375、1280、1440 寬，大標是兩行，在逗號後換行 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 360、375、430、768、1024、1280、1440 寬，大標和它上方的小字不蓋住任何城市名與城市點 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 搜尋框下的小字在 360 寬是一行、對比至少 4.5，六種寬度都不碰到暫停鈕 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 360 寬時搜尋提示字完整顯示；輸入的字仍是 16px -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 360 寬時導覽列的站名、副標、連結不重疊，導覽列仍是 64px 高 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 360、375、430、768、1280、1440 寬，淺色與深色，首頁都沒有水平捲軸 -> verify: `cd frontend && npm run build && node --test scripts/home.test.mjs`
- [ ] 頁尾有品牌名，也保留台灣時間那句 -> verify: `cd frontend && npx vitest run src/App.test.tsx`
- [ ] 共用元件、地圖、點陣與配色的檔案沒有改 -> verify: `git diff --exit-code origin/main -- frontend/src/index.css frontend/src/components/chip.tsx frontend/src/components/ui frontend/src/components/route-map.tsx frontend/src/components/dot-grid.tsx`
- [ ] `MASTER.md` 第 1 節的標語、第 3 節的首頁大標字級跟著改 -> verify: `grep -nE "別等存夠錢|84px" design-system/scholarship-agent/MASTER.md`
- [ ] 1280 與 375 寬、淺色與深色的截圖（工具只拍這兩種寬度，其他四種由上面的版面測試檢查） -> verify: `cd frontend && node scripts/screenshot.mjs --pr <PR編號> <網址> && node scripts/screenshot-gallery.mjs --pr <PR編號>`
- [ ] 前端全套 -> verify: `cd frontend && npm run build && npm test && npm run test:scripts`

檢查變更（寫進 A 的 issue）：
- 刪掉 `a11y.test.mjs`「訪客與管理員導覽列左上角站名都是 Find Scholarship」：只檢查站名對不對，使用者認為沒必要。
- `a11y.test.mjs` 兩個分頁標題測試：改成只檢查頁面名稱與只有一個 `<title>`，不比站名。
- `Home.test.tsx`、`home.test.mjs`：不再寫死大標與 `TPE → EUROPE`，保留結構檢查。

### 段 B：API 欄位
- [ ] `funding_level` 正常情況：生活費＋學費 100% 是 `full_living`，單一金額是 `amount`，沒有金額是 `unknown` -> verify: `cd backend && uv run pytest tests/test_amounts.py -q`
- [ ] 邊界一：學費 100% 但只有第一年、是範圍、或另有學費金額，不算明確全免 -> verify: `cd backend && uv run pytest tests/test_amounts.py -q`
- [ ] 邊界二：只給歐盟、沒核對通過、不屬於這一筆的金額都不算 -> verify: `cd backend && uv run pytest tests/test_amounts.py -q`
- [ ] 人工的 `funding_level` 蓋過程式算的，列表與詳細頁一致 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py -q`
- [ ] 有短名時列表與詳細頁都回傳短名；沒有時是 `null`，`name` 不變 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py -q`
- [ ] 搜尋只出現在短名裡的字，找得到那一筆，而且排在只有提供單位符合的前面 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py -q`
- [ ] 沒有短名的獎學金，搜尋結果和現在一樣 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py tests/test_list_filter.py -q`
- [ ] 列表的 `listed_at` 等於來源的建立時間 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py -q`
- [ ] 列表的查詢次數不隨筆數增加 -> verify: `cd backend && uv run pytest tests/test_card_fields_db.py -q`
- [ ] 列表仍不下載卡片用不到的內容 -> verify: `cd backend && uv run pytest tests/test_list_slim_db.py -q`
- [ ] 短名與人工 `funding_level` 重抽後還在 -> verify: `cd backend && uv run pytest tests/test_manual_fields_db.py -q`
- [ ] 空的短名、六種以外的 `funding_level`：整批不寫入 -> verify: `cd backend && uv run pytest tests/test_manual_fields_db.py -q`
- [ ] `apply_manual.py` 的報告寫出正確的改前與改後，`--restore` 能還原 -> verify: `cd backend && uv run pytest tests/test_manual_fields_db.py -q`
- [ ] 同步到雲端的規則不用改 -> verify: `cd backend && uv run pytest tests/test_publish_cloud_db.py -q`
- [ ] 重新產生 `schema.d.ts`，範例資料補上必填欄位，型別檢查通過 -> verify: `cd frontend && npm run gen:api && npm run build`
- [ ] 沒有新的遷移與套件 -> verify: `git diff --exit-code origin/main -- backend/migrations backend/uv.lock frontend/package-lock.json`
- [ ] 後端全套 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
- [ ] 規則檢查與前端全套 -> verify: `cd backend && uv run pytest -q ../scripts/tests && cd ../frontend && npm test && npm run test:scripts`

檢查變更：無（只補範例資料的新欄位，不改斷言）。

### 段 C：卡片與內頁（B 合併後）
- [ ] 改之前先補「外觀沒變」的測試：卡片底色、邊框、圓角、沒有陰影、票根虛線的 computed style，在還沒改的程式上就通過 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 卡片標題用短名，沒有短名時用原名 -> verify: `cd frontend && npx vitest run src/components/boarding-pass.test.tsx`
- [ ] 很長的名稱完整顯示，沒有被切掉 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 學位與適用範圍是膠囊；不確定或沒判斷的不顯示；名稱下只有提供單位 -> verify: `cd frontend && npx vitest run src/components/boarding-pass.test.tsx`
- [ ] 原本的獎學金類型、資料過舊、已封存、管理員標籤都還在 -> verify: `cd frontend && npx vitest run src/components/boarding-pass.test.tsx`
- [ ] 六種 `funding_level` 的補助文字都照設計的表，而且同一件事不重複 -> verify: `cd frontend && npx vitest run src/lib/funding.test.ts`
- [ ] 部分減免保留百分比與「第一年」 -> verify: `cd frontend && npx vitest run src/lib/funding.test.ts`
- [ ] 沒有金額的卡片與內頁都寫「金額請看官網」，沒有空白 -> verify: `cd frontend && npx vitest run src/components/boarding-pass.test.tsx src/pages/ScholarshipDetail.test.tsx`
- [ ] 路線、標題、補助、截止日、倒數、署名都在同一張卡的範圍裡 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 按複製：剪貼簿是這一筆的完整網址，沒有換頁，出現「已複製」後會消失 -> verify: `cd frontend && npx vitest run src/components/copy-link.test.tsx`
- [ ] Clipboard API 不能用時用舊方法複製 -> verify: `cd frontend && npx vitest run src/components/copy-link.test.tsx`
- [ ] 兩種方法都失敗時有提示 -> verify: `cd frontend && npx vitest run src/components/copy-link.test.tsx`
- [ ] 複製鈕至少 44×44px，用鍵盤按得到，有名稱 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 內頁 h1 與分頁標題用短名；和原名不同時列出原名，相同時不重複 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipDetail.test.tsx`
- [ ] 內頁的膠囊、補助文字和卡片一致 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipDetail.test.tsx`
- [ ] 帶篩選的列表 → 內頁 → 返回，網址與篩選都還在 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 360、375、430、768、1280、1440 寬，淺色與深色，列表與內頁都沒有水平捲軸 -> verify: `cd frontend && npm run build && node --test scripts/card.test.mjs`
- [ ] 共用元件、地圖、點陣與配色的檔案沒有改 -> verify: `git diff --exit-code origin/main -- frontend/src/index.css frontend/src/components/chip.tsx frontend/src/components/ui frontend/src/components/route-map.tsx frontend/src/components/dot-grid.tsx`
- [ ] `MASTER.md`「登機證卡片」那一列寫到膠囊、署名、複製鈕 -> verify: `grep -nE "登機證卡片.*膠囊.*署名.*複製" design-system/scholarship-agent/MASTER.md`
- [ ] 1280 與 375 寬、淺色與深色的截圖（工具只拍這兩種寬度，其他四種由上面的版面測試檢查） -> verify: `cd frontend && node scripts/screenshot.mjs --pr <PR編號> <網址> && node scripts/screenshot-gallery.mjs --pr <PR編號>`
- [ ] 前端全套 -> verify: `cd frontend && npm run build && npm test && npm run test:scripts`

檢查變更（寫進 C 的 issue）：
- `boarding-pass.test.tsx`、`ScholarshipDetail.test.tsx`：「碩士、博士 · 機構」改成分別檢查膠囊與提供單位，因為版面改了。
- `ScholarshipList.test.tsx`「卡片用白話寫出獎學金可以用在哪裡」：校名、學程名那一行刪掉了，改檢查膠囊。

### 段 D：排序、篩選、空狀態（B 合併後）
- [ ] 訪客預設依截止日，沒有截止日與已截止的在後 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 補助額度：依等級排，`full_living` 與 `living` 同級，同級依截止日 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 最新收錄：新到舊；同一個台灣日期依截止日；沒有值的最後 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 有搜尋字時多「相關程度」而且是預設；清掉搜尋字後它消失，回到原本的預設 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 管理員預設仍是依適合度，分組照舊 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 舊網址 `sort=deadline` 能用；看不懂的 `sort` 當成預設 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 截止日的分組標題只在依截止日時出現 -> verify: `cd frontend && npm run build && node --test scripts/list-grouping.test.mjs`
- [ ] 「全額含生活費」只留 `full_living`，不含 `living` -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 「30 天內截止」：今天與第 30 天算，第 31 天與已截止的不算 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 地區：英國獨立、有夥伴國的歐洲學程只算歐洲、沒寫國家的都不算 -> verify: `cd frontend && npx vitest run src/lib/regions.test.ts`
- [ ] 地區按鈕由資料產生：沒有英國的資料時，不出現「英國」 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 快速篩選、學位、搜尋取交集，「共 N 筆」是篩過的數字 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 快速篩選與排序存進網址，重新整理還在；按「清除所有篩選」全部清掉 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx`
- [ ] 篩到 0 筆時（包括只被快速篩選篩掉）有標題、清除按鈕、出路或例子；按清除後資料回來 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipList.test.tsx && npm run build && node --test scripts/search.test.mjs`
- [ ] 360、375、430、768、1280、1440 寬，淺色與深色，列表頁都沒有水平捲軸 -> verify: `cd frontend && npm run build && node --test scripts/list-grouping.test.mjs`
- [ ] 手機寬度時，新的按鈕至少 44px 高 -> verify: `cd frontend && npm run build && node --test scripts/list-grouping.test.mjs`
- [ ] 首頁、共用元件、地圖、點陣與配色的檔案沒有改 -> verify: `git diff --exit-code origin/main -- frontend/src/pages/Home.tsx frontend/src/index.css frontend/src/components/chip.tsx frontend/src/components/ui frontend/src/components/route-map.tsx frontend/src/components/dot-grid.tsx`
- [ ] 1280 與 375 寬、淺色與深色的截圖（工具只拍這兩種寬度，其他四種由上面的版面測試檢查） -> verify: `cd frontend && node scripts/screenshot.mjs --pr <PR編號> <網址> && node scripts/screenshot-gallery.mjs --pr <PR編號>`
- [ ] 前端全套 -> verify: `cd frontend && npm run build && npm test && npm run test:scripts`

檢查變更（寫進 D 的 issue），都在 `ScholarshipList.test.tsx`：
- 「訪客沒有排序的選項」：訪客現在有排序，改成檢查訪客看不到「依適合度」。
- 「管理員可以改成依截止日排序」：按鈕名稱改成「即將截止」。
- 「沒有符合的獎學金時有說明」：標題與按鈕文字換了，改成檢查有標題、有清除按鈕。

### 上線（主對話做，四段都合併後）
- [ ] 主目錄更新到有 B 的 `main`，重新建置前端、重開 API -> verify: `git log --oneline -1 && grep -n "short_name" backend/app/features/scholarships/manual.py`
- [ ] 修正檔試跑：0 個問題，筆數正確 -> verify: `cd backend && uv run python scripts/apply_manual.py <修正檔>`
- [ ] 寫入，記下備份檔位置 -> verify: `cd backend && uv run python scripts/apply_manual.py <修正檔> --apply`
- [ ] 更新封存狀態與預估申請期 -> verify: `cd backend && uv run python -m app.features.scholarships.cycles`
- [ ] 再跑一次修正檔，顯示要改 0 筆 -> verify: `cd backend && uv run python scripts/apply_manual.py <修正檔>`
- [ ] 同步試跑，可見筆數沒有變少 -> verify: `cd backend && uv run python scripts/publish_cloud.py`
- [ ] 正式同步 -> verify: `cd backend && uv run python scripts/publish_cloud.py --apply`
- [ ] 部署到 Vercel 預覽網址，使用者看過才公開（`main` 不會自動部署） -> verify: `cd frontend && npm run check:ui -- <預覽網址> <預覽網址>/scholarships`

## 門檻
| 門檻 | 有沒有碰到 |
| --- | --- |
| 1 資料表變更 | 沒有。新欄位存在現有的 `extracted["manual"]`，`listed_at` 讀現有欄位 |
| 2 刪資料、改 git 歷史 | 沒有刪除。會在真實資料庫寫人工值：先試跑，`--apply` 會自動備份，`--restore <備份檔>` 可還原 |
| 4 對真人發出訊息 | 沒有。`apply_manual.py` 不寫變更紀錄、不送通知 |
| 5 花錢 | 沒有新的付費呼叫，短名與補助程度都是人工。附了引用的人工值，官網刪掉那句話時會觸發一次現有的重抽 |
| 6 新套件 | 沒有。圖示用已安裝的 `lucide-react` |
| 8 架構決定 | 有一項：短名改變 ADR-164「只用原名稱」。使用者已選 1A，寫成 ADR-171 |

## 風險
1. **B 沒合併，C、D 不能開工**：兩段都要用新欄位。第一波先盯 B。
2. **人工資料太早寫會讓背景工作失敗**：舊程式看到不認得的人工欄位會丟錯誤，那筆獎學金重抽就會失敗。所以要等主目錄的程式有 B 才寫；要退回 B 時，先用備份還原資料，再退程式。
3. **備份還原的是整筆資料**：寫入後隔了好幾天才還原，會蓋掉中間每日檢查的更新，所以寫完當天就要確認。
4. **PR #167（draft）和 B 改到同樣的檔案**：後合併的要解衝突。
5. **「30 天內截止」效果有限**：開放中 266 筆，有 119 筆符合，接近一半。
6. **「全額含生活費」可能對象不同**：31 筆的生活費和學費寫的適用對象文字不同。抽看多半是同一群人的不同寫法，但有幾筆的學費減免對象比較廣。做資料準備時逐筆看，不對的用人工值改。
7. **短名可能過期**：短名沒有引用，官網換了內容它也不會自動消失。官網改名時要人工更新。
8. **短名寫入前搜不到短名**：B 合併後、人工資料寫入前，搜尋結果和現在一樣。
9. **訪客最多晚 20 分鐘看到新資料**：CDN 快取。
10. **沒查過「沒錢也要飛」是否已有人使用**：公開宣傳前要查商標與社群帳號。
11. **本機工作台複製的連結是本機網址**：連結用目前的網站位址組成，要分享給別人時，請從公開網站複製。

## Agent 自行決定
- 大標上限 84px：1280、1440 寬離城市名 43px、離圓點 23px；1024 寬以下照 `8vw` 算，字級和現在一樣。
- 副標 12px：設計系統規定說明文字不小於 12px。
- 工作台左上角也放副標：和訪客共用同一個元件，不用維護兩份。
- 署名用合格的次要文字色，不另外調更淡的顏色。
- 搜尋時不列「依適合度」：現在搜尋時按它本來就沒有作用。
- 手機的篩選列用換行，不用橫向捲動。
- 沒有金額的生活津貼寫「有生活津貼，金額請看官網」。
- `funding_level` 設為 API 的必填欄位，範例資料由 B 補，C、D 就不用處理「沒有這個值」。
- 四段都合併、資料也寫好後才部署一次，訪客不會看到改到一半的網站。
