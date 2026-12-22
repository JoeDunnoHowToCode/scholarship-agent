# 獎學金分類重整計畫：「綁在哪」＋找真正官網（2026-12-19）

狀態：**計畫已核准（使用者 2026-12-19 回「1b 2c」）**（issue #102）。PR 1、2、4 已合併；**PR 3 於 2026-12-22 改成「Claude 一次性人工找官網」，使用者已核准**（見「PR 3 改做法的決定」）。軌道：一般功能（Gate 1–3）。核准前不動 `backend/`、`frontend/`。

## 問題

資料是照「網頁」分，不是照「獎學金」分，造成三種問題（2026-12-19 唯讀查詢本機 DB）：

| 數字 | 值 |
| --- | --- |
| 網頁列表看得到的獎學金（`duplicate_of IS NULL AND status<>'archived' AND source_id IS NOT NULL`） | **322 筆**，來自 216 個來源（main chat 12-18 查是 321／215；背景程式每天在跑，數字會小幅浮動） |
| 來自 Erasmus Mundus 學程網站（`sources.parent_id = 1`） | 200 筆／152 個來源 |
| 來自其他網站（大學、政府） | 122 筆／64 個來源 |
| `key='main'`／`key<>'main'`（ADR-108 focus 舊產物，ADR-152 後不再更新） | 207／115 |

1. **同學程主角＋分身**：同一個學程網站上，同一個 Erasmus Mundus 獎學金被抽成兩三張卡（MITRA #17/#2385、Global-MINDS #171/#2538/#2544…）。
2. **外部獎學金被不同學校網頁各抽一次**：Chevening #2（官網）/#3898（Northumbria）/#6035（Westminster）；Aziz #5636（Exeter）/#5684（Coventry）/#6036（Sussex）；Eiffel #414/#2483。`dedup.py` 的「提供者＋名稱」因提供者寫法不同而失效。
3. **詳細頁「同頁其他獎學金」點不過去**：`other_scholarships` 共 291 次提及（77 個主角頁、276 個不同名稱），其中 **94 次**對得到一張看得到的卡，但只顯示純文字。

### 這次查到、會影響設計的 4 件事

1. **`provider` 欄位不可靠**：Sussex 頁的 Aziz（#6036）、Loughborough 頁的 Chevening Partnership／Commonwealth（#6389/#6390）、Turku 頁的 Fulbright（#6388）、York 頁的 COLFUTURO（#5670），提供者都被寫成該大學。只看提供者會漏判 → 規則加「名稱關鍵字」，提供者與名稱矛盾時判「不確定」交給使用者。
2. **只靠連結，約三分之一找不到官網**：用快照實測（連結文字含獎學金名稱才算）：
   - `other_scholarships` 291 次提及：外站連結 52、同站連結 135、**找不到連結 104（36%）**。
   - 要隱藏的 29 張線索卡：外站連結 11、同站 4、**找不到 14**。
   - 計畫因此把比對放寬成「連結文字含名稱」**或**「連結就在引用原文那個段落裡」（見設計），實際找到率在 PR 3 實測後回報。
3. **`other_scholarships` 本來就不列外部資助**：主抽取的 schema 說明寫「只列出名字、簡介或連結的外部資助管道（政府獎學金、基金會、貸款等）不要列」（`schemas.py:274`）。所以「跟人走」的線索**只來自既有的卡**（上面 115 筆 focus 舊產物與少數主角），新加入的網頁上提到 Chevening 不會自動變成線索。決定 2 說不改提示詞，所以這是**已知限制**，列在範圍外。
4. **每天的 `dedup.main()` 會整批重算 `duplicate_of`**（`pipeline/jobs.py:409`）：新的去重規則必須寫進 `find_duplicates` 本身，否則隔天會被洗掉。好處是回填＝第一次跑、還原＝改回程式再跑一次。

## 使用者決定（main chat 2026-12-18～19，原樣記錄）

| # | 題目 | 選擇 |
| --- | --- | --- |
| 1 | 上線時機 | 「做完再上」：分類重整完成才上線 |
| 2 | 方向 | **A**：每張卡仍是一筆獎學金，加一個「綁在哪」標籤：跟人走（可帶去多所學校）／綁學校／綁學程／不確定。規則判斷（`parent_id=1`→綁學程；提供者是政府、基金會、公司→跟人走；其他→綁學校），不改提示詞、不重抽。「屬於哪個學校或學程」由來源算（學程用來源名稱、學校用網域分組），不另建學校表 |
| 3 | 卡片的來源 | 第三方網頁只是**線索**；卡片的來源必須是**真正官網**；詳細頁**不寫**「哪些學校也提到它」 |
| 4 | 問題 4 | **A**：找不到或抓不到官網的卡片**先不顯示**，等找到官網才出現 |
| 5 | 問題 3 | **A**：兩個單位合辦的（例：Fulbright–University of Roehampton #5650），以**學校網頁**為真正來源。其他規則：政府／基金會→該單位官網；學校自己的→學校官網；Erasmus Mundus 學程本身的獎學金→學程網站；學程網站提到的某校獎學金（例：Quantum Scholarships #5680）→該校官網 |
| 6 | 問題 2 | **A**：只從提到它的網頁上的**連結**找官網，不用搜尋、不用手動貼。找到後用程式核對名稱與主辦單位（參考 `discovery/new_url.py` 的 `decide_new_url`），對不上不採用 |
| 7 | 問題 1 | **C**：加入來源前，先讓 AI **只讀那一句原文**快篩「台灣人有沒有可能申請」，可能的才加成正式來源。新提示詞要有版本號 |
| 8 | 焦點 | **A**（產品優先）：agent 與 RAG 暫停，不在這次範圍 |

使用者原話（第 3 點）：

> 那張卡應該是要說：不管怎樣，如果是在其他學校的官網看到這個資訊，就應該要排進抽取的行列，一定要找到它的來源到底是哪裡……就算是在別的學校網頁看到它，那也只是一個抽取的來源。你還是要去找它真正的來源是什麼……綁學程的那個感覺也是一樣

### 計畫審查的決定（2026-12-19，PR #104 對話）

| 題目 | 選擇 | 說明 |
| --- | --- | --- |
| 1 核准計畫 | **B** | 核准；但 PR 3（AI 快篩、自動加入來源，花錢的部分）做到時再問一次 |
| 2 外部資助不在 `other_scholarships`（提示詞沒改，新網頁上的 Chevening 這類不會成為線索） | **C** | 先不決定，等 PR 3 實測找到率與費用後再問 |

使用者原話：「1b 2c」

### PR 3 改做法的決定（main chat 2026-12-22）

| 題目 | 選擇 | 說明 |
| --- | --- | --- |
| PR 3 怎麼做 | **B** | A 自動化（建表＋快篩＋每日檢查）／**B Claude 做一次、只看連結**／C Claude 做一次、也可以搜尋 |
| 決定 1B 的「動工前再問一次」 | 已核准 | 就是這一次的回覆 |
| 決定 6（只從連結找） | 不變 | 不用搜尋、不用手動貼網址 |

使用者原話：

> 其實為什麼不要你直接做一做就好了，api就拿來維護就好？

> B，你做一次只看連結

後果：不建 `official_lookups` 表（沒有遷移）、不寫 `screen-1` 提示詞、不接每日檢查。以後新網頁上的提及不會自動找官網，要定期用 `leads missing` 指令列出來，再叫 Claude 補一次。決定 7 的「AI 快篩」改由 Claude 讀整頁判斷。

另：Global-MINDS 這類「同學程分身」不是來源問題（學程網站本來就是真正來源），用去重規則處理。

## 設計草圖

### 名詞

| 名詞 | 意思 | 例子 |
| --- | --- | --- |
| 綁在哪（`tie`） | 這個獎學金拿了之後能去哪裡讀 | Chevening 可以去英國很多學校；Bath Global Excellence 只能讀 Bath |
| 線索頁 | 提到這個獎學金、但不是它主辦單位的網頁 | Northumbria 網頁上介紹 Chevening |
| 真正官網 | 主辦單位自己的網頁（決定 5 的規則） | chevening.org |
| 線索卡 | 從線索頁抽出來的卡（`off_site = true`），列表不顯示 | #3898、#6035 |

### 資料模型（遷移：門檻 1）

`scholarships` 新增 2 欄：

| 欄位 | 型別 | 意思 |
| --- | --- | --- |
| `tie` | `String(16)`，可空 | `portable` 跟人走／`school` 綁學校／`programme` 綁學程／`unclear` 不確定；空值＝還沒判斷 |
| `off_site` | `bool`，預設 `false` | `true`＝這張卡是在線索頁看到的，列表與搜尋不顯示，等官網那筆出現後改指向它（`duplicate_of`） |

**（2026-12-22 取消，改用名單檔 `backend/data/leads/*.csv`）** 新表 `official_lookups`（找官網紀錄；每次提及一筆，讓背景工作冪等、也留下為什麼沒加的原因）：

| 欄位 | 型別 | 意思 |
| --- | --- | --- |
| `id` | `BigInteger` 主鍵 | |
| `scholarship_id` | FK → `scholarships.id` | 提到它的那張卡（主角頁）或線索卡本身 |
| `name` | `Text` | 被提到的獎學金名稱 |
| `evidence` | `Text`，可空 | 那一句原文（快篩只讀這句） |
| `page_hash` | `String(64)` | 線索頁快照的內容雜湊；同網址＋同雜湊就不重做（冪等） |
| `link_url` | `Text`，可空 | 找到的官網連結 |
| `step` | `String(16)` | `no_link` 找不到連結／`mismatch` 核對不過／`not_eligible` 快篩說不可能／`linked` 已在名單、已連結／`added` 已加成來源 |
| `reason` | `Text`，可空 | 白話原因（例：「官網上找不到 Aziz Foundation」） |
| `screen_version` | `Text`，可空 | 快篩提示詞版本（`screen-1`） |
| `official_source_id` | FK → `sources.id`，可空 | 已連結或新加的官網來源 |
| `created_at` | `DateTime(tz)` | |

`sources.discovery` 新增值 `lead`（從線索頁連結找到的）；`discovery` 是文字欄位（`native_enum=False`），**不用遷移**。

不新增學校表（決定 2）：「屬於哪個學校／學程」由來源算：

- 綁學程：學程名稱＝`sources.name`（例：`Global MINDS European Master in…`）。
- 綁學校：用來源網址的**網域**分組（`education.ki.se`→`ki.se`；`.ac.uk` 這類兩段尾碼保留三段：`www.bath.ac.uk`→`bath.ac.uk`）；學校名稱＝該組主角卡最常見的 `provider`。
- 跟人走：名稱＝`provider`（原文，不翻譯）。

### 規則：判斷「綁在哪」（`app/features/scholarships/scope.py`，純函式，不花 AI）

輸入：卡片名稱、提供者、`key`、來源的 `parent_id`／`kind`、同來源主角的提供者。依序判斷，第一條成立就停：

| 順序 | 條件 | 結果 | 例 |
| --- | --- | --- | --- |
| 1 | 來源是學程網站（`parent_id=1`）且是主角 | 綁學程 | #17 MITRA |
| 2 | 學程網站、名稱含 Erasmus（Erasmus+ 移動補助等） | 綁學程 | #5405 |
| 3 | 學程網站、提供者是外部單位關鍵字（Ministry、Foundation、Region of、Government、Trust…） | 跟人走（線索卡） | #2483 Eiffel、#6150 Ramón Areces |
| 4 | 學程網站、提供者是另一所大學（不在主角提供者裡） | 綁學校（線索卡，真正官網是那所學校） | #5680 Quantum UGA |
| 5 | 學程網站、其他 | 綁學程 | #2512 PlantHealth Consortium |
| 6 | 非學程網站、來源 `kind` 是政府／機構 | 跟人走（官網卡） | #2 Chevening、#311 NL、#414 Eiffel |
| 7 | 非學程網站、提供者是外部單位關鍵字 | 跟人走（線索卡） | #3898、#5636 |
| 8 | 非學程網站、**名稱**有外部單位關鍵字但提供者是學校自己 | 不確定 | #6036 Aziz（提供者寫 Sussex） |
| 9 | 其他 | 綁學校 | #5492 Bath |

合辦（決定 5）：使用者在「不確定」清單裡選成「綁學校」的，`off_site` 維持 `false`，學校頁就是真正來源。

規則判斷只在 `tie` 為空時填；使用者手動決定的值用指令寫入（`python -m app.features.scholarships.scope set <id> <tie>`），規則不覆寫。

### 原型結果（2026-12-19，`/tmp` 唯讀原型，PR 1 正式實作後重算）

| 分類 | 筆數 |
| --- | --- |
| 綁學程 | 190 |
| 綁學校 | 100 |
| 跟人走（官網卡：#2、#311、#414） | 3 |
| 跟人走（線索卡） | 14 |
| 綁學校（學程網站上的他校獎學金，線索卡） | 5 |
| 不確定 | 10 |
| 合計 | 322 |

**決定 4「先不顯示」的確切數量：19 張確定 ＋ 最多 10 張看你怎麼判「不確定」＝ 19–29 張**（main chat 粗估 40–60，實際較少，因為大學自己的獎學金都在學校官網上）。其中 3 張（#3898、#6035→#2 Chevening；#2483→#414 Eiffel）官網已在名單，會直接指過去；其餘要等找到官網。

**線索卡（19 張，會先不顯示）**

| # | 名稱 | 線索頁 | 連結實測 |
| --- | --- | --- | --- |
| 2413 | INFN scholarship | 學程 #40 | 找不到 |
| 2417 | Region of Normandy scholarship | 學程 #40 | 找不到 |
| 2483 | Eiffel Scholarships | 學程 #130 | 外站（官網 #414 已在名單） |
| 3898 | Chevening Scholarships | Northumbria | 外站（官網 #2 已在名單） |
| 4806 | Geekess Scholarship | London School of Innovation | 找不到 |
| 5583 | CBTI Churches Together Hardship Fund | Cumbria | 找不到 |
| 5584 | Snowdon Master's Scholarship | Cumbria | 外站 |
| 5636 | Aziz Foundation scholarships | Exeter | 外站 |
| 5682 | Instituto Trajetórias - Scholarships | DTU | 外站 |
| 6035 | Chevening Scholarship | Westminster | 外站（官網 #2 已在名單） |
| 6150 | Ramón Areces Foundation Grant | 學程 #189 | 找不到 |
| 6156 | Franco-German University (UFA) scholarship | 學程 #111 | 找不到 |
| 6221 | Swedish Institute's Scholarships for Global Professionals | Konstfack | 找不到 |
| 6401 | Educations.com Master Degree Scholarship | Malmö | 找不到 |
| 2399 | Contribution to travel and installation costs（L'Aquila） | 學程 #45 | 找不到 |
| 2500 | Paris-Saclay scholarships | 學程 #150 | 同站 |
| 2534 | SMARTS-UP Graduate Schools programme（Paris Cité） | 學程 #208 | 找不到 |
| 2551 | Paris-Saclay Scholarships | 學程 #3801 | 同站 |
| 5680 | Quantum Scholarships for UGA Grenoble students | 學程 #137 | 找不到 |

**不確定（10 張，PR 1 會再列一次讓你逐張選）**

| # | 名稱 | 提供者欄位 | 為什麼不確定 |
| --- | --- | --- | --- |
| 312 | DAAD Zuse School of Embedded Composite AI | DAAD / TU Dresden / … | 政府機構＋學校合辦 |
| 5650 | The Fulbright-University of Roehampton Award in Dance | University of Roehampton | 合辦（決定 5 → 多半綁學校） |
| 5651 | The Fulbright-University of Roehampton Scholar Award | University of Roehampton | 同上 |
| 5670 | COLFUTURO Scholarship Loan programme | University of York | 名稱是哥倫比亞貸款機構，提供者寫 York |
| 5684 | AZIZ Foundation Scholarships | Coventry University | 名稱是基金會，提供者寫學校 |
| 6036 | Aziz Foundation Scholarship (2027) | University of Sussex | 同上 |
| 6188 | A. Wilhelmsen Foundation Scholarship | BI Norwegian Business School | 基金會出錢、可能只給 BI 學生 |
| 6388 | Fulbright Graduate Award | University of Turku | 可能是 Fulbright Finland 的、也可能是 Turku 合辦 |
| 6389 | Chevening Partnership Scholarships | Loughborough University | Chevening 與學校合辦 |
| 6390 | Commonwealth Master's Scholarships | Loughborough University | 英國政府計畫，學校只是介紹 |

（main chat 列的 15–20 筆是粗估；規則原型實際只有 10 筆不確定。PR 1 正式規則跑完若數字不同，以 PR 1 輸出為準。）

### 去重：依「綁在哪」分開處理（修改 ADR-048，全部寫進 `dedup.find_duplicates`）

| 類型 | 規則 | 例 |
| --- | --- | --- |
| 綁學程 | 同一個學程來源上，非主角卡的正規化名稱＝主角，**或**金額與主角完全相同（整個 `amount` 字串）→ 分身，指向主角 | #2385→#17、#2538/#2544→#171、#2466→#69、#2467→#36、#2516→#108；原型另找到 #6131→#29、#6155→#84、#6141→#49 待 PR 2 確認；#2463（Partial grants，金額不同）**不算** |
| 跟人走 | 線索卡指向同一個官網來源的主角卡（用名稱核心字連，見 PR 2 實作調整） | #3898、#6035→#2；#2483→#414 |
| 綁學校 | 維持既有「網址」與「提供者＋名稱」規則；只在同一網域組內比 | — |
| 不比對 | 不同類型之間不合併；「不是重複」名單必須維持分開 | Erasmus+ #2477/#5681、Paris-Saclay #2500/#2551（兩張都是線索卡，各自等官網）、Bath #5492/#6133–6135、Cate Haste #6037/#6038、Madrid/Bordeaux #5405/#5406 |

**PR 2 實作調整（2026-12-21，issue #128，資料查詢後）**：

- 綁學程：只比**使用中**的非主角卡（封存的不比）；「金額相同」改成「去掉括號條件後的金額項目集合相同」；另加「兩張都沒金額且截止日相同」。例：#6131 與 #29 金額只差括號裡的「EMJM scholarship holders」→ 項目相同；#6141（IDOHNext）與 #49 都沒金額、截止日都是 2027-01-15、引用同一批快照 → 分身。
- 跟人走：PR 3 的表還沒建，先用「線索卡（使用中、`off_site=true`）名稱的核心字（正規化後去掉 scholarship(s)／programme／program）包含在使用中官網卡（`off_site=false`）的核心字裡」連起來。例：`Chevening Scholarships`→`chevening` ⊂ `chevening`（#2）；`Eiffel Scholarships`→`eiffel` ⊂ `franceexcellenceeiffel`（#414）。（PR 3 2026-12-22 改成不建表，所以維持這個做法。）
- 代表的排序加一條：使用中優先 → **不是線索卡優先** → id 小優先（避免官網卡 id 較大時被線索卡蓋掉）。

`duplicate_of` 預計變動：分身 5–8 筆＋已有官網的線索卡 3 筆＝**8–11 筆**；另外 `off_site=true` 19–29 筆。還原方式：把 `find_duplicates` 改回、`off_site` 設回 `false`（一行 SQL，id 清單記在 PR 2 的 PR 本文）。

### 資料流：找真正官網（PR 3，2026-12-22 改成一次性人工）

```
主角頁的 other_scholarships ＋ 線索卡（封存的不做）
  → Claude 在提到它的網頁快照裡找連結（連結文字含名稱，或連結在那段原文裡；外站也算）
  → 打開連結，核對名稱、主辦單位、台灣人有沒有可能申請
  → 名單 backend/data/leads/2026-12.csv（每筆一列，附一句理由，PR 裡給使用者審）
  → 使用者同意花費後：leads add 把 added 加成正式來源（discovery=lead、status=approved）
  → 下一輪每日檢查抓取並抽取 → dedup 把跟人走的線索卡指到官網卡
```

結果的意思：

| 結果 | 意思 |
| --- | --- |
| `added` | 找到官網，要加成新來源 |
| `linked` | 官網已經是來源（包括：就是這一頁、已有別的來源、和名單裡另一列同一頁） |
| `no_link` | 提到它的網頁上沒有通往官網的連結 |
| `mismatch` | 有連結，但打開後不是這個獎學金的官網 |
| `not_eligible` | 原文或官網寫明台灣人不能申請（或已永久停辦） |
| `fetch_failed` | 連結打不開、被擋，沒辦法核對 |

判斷順序：原文就寫明限定別國國籍 → `not_eligible`（連結打不開也算）；看不出來就當可能。

指令（`app/features/scholarships/leads.py`）：

| 指令 | 做什麼 |
| --- | --- |
| `python -m app.features.scholarships.leads add <csv> --dry-run` | 只印要加幾個、預估費用，不寫入 |
| `python -m app.features.scholarships.leads add <csv>` | 把 `added` 加成來源；重跑不重複；已被排除或停用的來源不動 |
| `python -m app.features.scholarships.leads missing` | 列出資料庫有、`data/leads/*.csv` 還沒有的提及 |

### 介面

**API**（`app/features/scholarships/api.py`）

| 位置 | 變更 |
| --- | --- |
| `ScholarshipRow`、`ScholarshipDetail` | 加 `tie: Literal["portable","school","programme","unclear"] \| None`、`tie_owner: str \| None`（跟人走＝提供者、綁學校＝學校名、綁學程＝學程名） |
| `GET /api/scholarships` | 預設排除 `off_site=true`；加篩選 `tie=portable\|school\|programme` |
| `ScholarshipDetail` | `other_scholarships`（純文字）改成 `siblings: list[{id, name, name_zh}]`：同學程（同來源）或同校（同網域組）看得到的其他卡，最多 20 張；不列「哪些學校也提到它」（決定 3） |
| 詳細頁打開 `off_site=true` 的卡 | 有代表就導向代表；沒有回 404（和不存在一樣） |

**卡片小字標籤（白話）**

| `tie` | 標籤 |
| --- | --- |
| `portable` | 可帶去多所學校・UK Government |
| `school` | 只限這所學校・University of Bath |
| `programme` | 只限這個學程・Global MINDS European Master… |
| `unclear` | 不顯示標籤（不讓使用者看到「不確定」這種內部狀態） |

**前端**：`ScholarshipList.tsx` 卡片加標籤、篩選列加「可帶去多所學校／只限學校／只限學程」；`ScholarshipDetail.tsx` 的「同頁其他獎學金」改成「同校的其他獎學金」或「同學程的其他獎學金」，每張可點。

### 邊界情況

- 線索頁上的連結指向首頁（例：`aziz.org.uk`），頁面上找不到名稱 → `mismatch`，不加。
- 同一個官網被多頁提到（Chevening 被 3 頁提到）→ 第二次起 `linked`，不重複加來源。
- 官網被加入後抓不到（403／壞掉）→ 走既有 ADR-080／116 流程；線索卡繼續不顯示（決定 4）。
- 官網抽出的名稱和線索卡不同（「Chevening Scholarships」vs「Chevening Scholarship」）→ 用正規化名稱＋官網來源 id 連，不比名稱字面。
- 讀整頁還是看不出國籍限制 → 當成可能（寧可多抽一個，也不漏掉）。
- 線索頁本身消失（快照不再更新）→ 已加的官網來源不受影響。
- `other_scholarships` 有、但頁面上沒有任何連結的 104 次（36%）→ 只記 `no_link`，不顯示、不加；PR 3 報告列出數量。
- 學校網域分組：`en.aau.dk` 與 `masters.au.dk` 是不同學校（aau.dk、au.dk），不會被併。

### 範圍外

- 改主抽取提示詞、重抽（決定 2）；所以**新網頁上提到的外部獎學金（例如 Chevening）不會變成線索**（`other_scholarships` 本來就排除外部資助）。要補這塊得改提示詞，另開題。
- 搜尋引擎或手動貼網址找官網（決定 6）。
- 學校資料表（決定 2）。
- agent、RAG（決定 8）。
- 上線（決定 1：做完才上，上線屬於階段 3 雲端計畫）。
- 既有封存的 79 次提及（`other_scholarships` 對到封存卡）：不動。

## 費用（門檻 5）

2026-12-21 main chat 實測：395 個新來源第一天的 `llm_calls`，扣掉已停用的 focus。

| 項目 | 平均 | 中位數 |
| --- | --- | --- |
| 一般網頁來源第一次抽取 | NT$0.41 | NT$0.32 |
| 長 PDF 來源第一次抽取 | NT$6.21 | — |
| 所有來源混合 | 約 NT$0.65 | — |
| 快篩 | NT$0（取消，由 Claude 讀） | — |
| 之後每週檢查 | 原文沒變不花 AI（ADR-079、150） | — |

這次要加幾個、預估多少錢，見下面「PR 3 結果」。**正式寫入本機資料庫前，先在對話列出數字等使用者同意。**

## 架構審查（新增 ADR，計畫核准後才寫進 `docs/adr.md`）

編號：main 最新 ADR-162；open PR #101 已佔 **ADR-163** → 本計畫用 **ADR-164**（寫入前再 `git fetch` 確認）。

草稿：

> ### ADR-164 獎學金依「綁在哪」分類，卡片來源一定是真正官網（issue #102，使用者 2026-12-18～19 選定）
> - 決定：每張卡加 `tie`（跟人走／綁學校／綁學程／不確定，規則判斷、不花 AI）；第三方網頁只當線索，Claude 一次性從線索頁的連結找官網並核對，名單經使用者審過才加成正式來源（`discovery=lead`）；找不到官網的線索卡不顯示；去重依類型分開；詳細頁改列同校／同學程其他卡
> - 理由：資料照網頁分造成重複與點不過去（Chevening ×3、Erasmus Mundus 分身、94 次提及點不過去）
> - 後果：修改 ADR-048（去重改依類型，跟人走以官網來源連結）；修改 ADR-108／152（「同頁其他獎學金」純文字改成可點的同校／同學程卡）；ADR-149 不變（沒有自動加入來源；之後新網頁上的提及要定期叫 Claude 補）；19–29 張卡在找到官網前從列表消失；新網頁上的外部獎學金不會自動成為線索（提示詞沒改）

和品質屬性的關係：

- 結果準確可信：↑（來源一定是主辦單位；重複減少）。代價：19–29 張卡暫時看不到（決定 4 已接受）。
- 盡快做出能用的版本：↓（5 個 PR，決定 1「做完再上」已接受）。
- 每月費用上限：一次性最壞約 NT$215，不衝突。

## 要測的行為

| 行為 | 目標測試檔 |
| --- | --- |
| 規則把各類卡判成正確的 `tie` 與 `off_site`（9 條規則各 1 例＋矛盾→不確定） | `tests/test_scope.py` |
| 規則不覆寫使用者手動設的 `tie` | `tests/test_scope_db.py` |
| 學校網域分組（子網域、`.ac.uk`） | `tests/test_scope.py` |
| 綁學程分身：名稱或金額同主角→指向主角；Partial grants 不算 | `tests/test_dedup.py` |
| 跟人走線索卡指向官網主角；「不是重複」名單維持分開 | `tests/test_dedup.py` |
| 每日 `dedup.main()` 重跑不會洗掉新規則的結果 | `tests/test_dedup_db.py` |
| 名單檔格式正確、每筆有理由、`added` 的網址不重複 | `tests/test_leads.py` |
| 只加 `added`、重跑不重複、不動已排除的來源、dry-run 不寫入、列出名單外的提及 | `tests/test_leads_db.py` |
| 列表排除 `off_site`、`tie` 篩選、回傳 `tie_owner` | `tests/test_scholarship_labels_db.py`（既有的列表 API 測試檔） |
| 詳細頁 `siblings` 同校／同學程、`off_site` 卡導向代表或 404 | `tests/test_multi_scholarship_db.py` |
| 卡片標籤白話、`unclear` 不顯示；篩選；詳細頁同校卡可點 | `frontend/src/pages/ScholarshipList.test.tsx`、`ScholarshipDetail.test.tsx` |

## 清單

每一項做完，把指令的真實輸出貼在下面才打勾。每段一個 PR，前一段合併後才開下一段的 worktree。

### PR 1：欄位＋規則＋回填，列出不確定的給使用者

- [x] 遷移：`scholarships.tie`、`off_site`（手寫遷移 `a2aee1c94d3f`，先套用再改 model）-> verify: `cd backend && uv run alembic upgrade head && uv run alembic check`
  ```
  INFO  [alembic.runtime.migration] Running upgrade f3a8d2c1b9e4 -> a2aee1c94d3f, scholarships 加「綁在哪」（tie）與「線索卡」（off_site）兩欄…
  No new upgrade operations detected.
  ```
- [x] 9 條規則判斷 `tie` 與 `off_site` -> verify: `cd backend && uv run pytest tests/test_scope.py -q`
  ```
  8 passed in 0.01s
  ```
- [x] 學校網域分組 -> verify: `cd backend && uv run pytest tests/test_scope.py -q -k domain`
  ```
  1 passed, 7 deselected in 0.01s
  ```
- [x] 規則只填空值、不覆寫手動設定；`scope set` 指令 -> verify: `cd backend && uv run pytest tests/test_scope_db.py -q`
  ```
  4 passed, 1 warning in 0.28s
  ```
- [x] 抽取存檔後自動判斷新卡 -> verify: `cd backend && uv run pytest tests/test_scope_db.py -q -k extract`
  ```
  1 passed, 3 deselected, 1 warning in 0.14s
  ```
- [x] 回填並印出分類統計與不確定清單（只印 id、名稱、提供者）-> verify: `cd backend && uv run python -m app.features.scholarships.scope report`
  ```
  規則這次判斷了 966 張還沒有 tie 的卡
  看得到的卡：322 張
  綁學程：190
  綁學校：100
  跟人走（官網卡）：3
  跟人走（線索卡）：14
  綁學校（學程網站上的他校獎學金，線索卡）：5
  不確定：10
  綁學校的卡來自 57 個學校網域
  ```
  和原型完全相同；看得到的 `off_site=true` 19 張 id 和上面「線索卡」表一致。966 張含封存與重複的卡；1 張沒有來源的卡不判斷。
- [x] 使用者逐張決定「不確定」的卡（A/B/C），用 `scope set` 寫入 -> verify: `cd backend && uv run python -m app.features.scholarships.scope report`

  使用者 2026-12-20 原話：「那這些你可以直接判斷吧？」→ agent 依各卡網頁快照的原文判斷：

  | # | 決定 | 原文依據 |
  | --- | --- | --- |
  | 312 DAAD Zuse School（SECAI） | 綁學程 | 只給 SECAI（TU Dresden＋Leipzig 合組）的 AI 碩士生，形狀和 Erasmus Mundus 學程相同；DAAD 網站就是官網 |
  | 5650 Fulbright–Roehampton Dance | 綁學校 | 「full tuition fee waiver from Roehampton」，只限 Roehampton 舞蹈碩士 |
  | 5651 Fulbright–Roehampton Scholar | 綁學校 | 在 Roehampton 的系所做研究或教學 |
  | 5670 COLFUTURO（York） | 綁學校 | 「We grant a 25% tuition fee discount to … COLFUTURO-sponsored students」：卡片寫的是 York 自己的折扣 |
  | 5684 Aziz（Coventry） | 跟人走（線索卡） | 「scholarships to support British Muslims to study at UK universities」：介紹的是基金會本身 |
  | 6036 Aziz（Sussex） | 綁學校 | 「Funding type: Partnership. A full fee waiver」：Sussex 自己的合辦減免 |
  | 6188 A. Wilhelmsen（BI） | 綁學校 | 經 BI 入學系統申請、由 BI 頒發 |
  | 6388 Fulbright（Turku） | 綁學校 | 「Fulbright-University of Turku Graduate Award … at the University of Turku」 |
  | 6389 Chevening Partnership（Loughborough） | 綁學校 | 「Loughborough University is offering 1 fully funded Chevening Partnership Scholarship」；一般的 Chevening 已有官網卡 #2 |
  | 6390 Commonwealth Master's（Loughborough） | 跟人走（線索卡） | 「open to students from low and middle-income Commonwealth countries to study a full-time master's」：英國政府計畫，學校只是介紹 |

  ```
  規則這次判斷了 0 張還沒有 tie 的卡
  看得到的卡：322 張
  綁學程：191
  綁學校：107
  跟人走（官網卡）：3
  跟人走（線索卡）：16
  綁學校（學程網站上的他校獎學金，線索卡）：5
  不確定：0
  綁學校的卡來自 58 個學校網域
  ```
  決定 4「先不顯示」的確切數量：**21 張**（19＋#5684、#6390）。
- [x] PR 1 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```
  548 passed, 2 warnings in 9.08s
  All checks passed!
  Success: no issues found in 140 source files
  ```

### PR 2：去重依類型

- [x] 綁學程分身指向主角（名稱或金額同）；Partial grants 不算 -> verify: `cd backend && uv run pytest tests/test_dedup.py -q -k programme`
  ```
  2 passed, 7 deselected in 0.11s
  ```
- [x] 跟人走線索卡指向官網主角（#3898、#6035→#2；#2483→#414）-> verify: `cd backend && uv run pytest tests/test_dedup.py -q -k portable`
  ```
  1 passed, 8 deselected in 0.11s
  ```
  不建 `official_lookups`，改用名稱核心字包含（「Agent 自行決定」第 22 點）；PR 3 建表後改用官網來源 id。
- [x] 「不是重複」名單維持分開 -> verify: `cd backend && uv run pytest tests/test_dedup.py -q -k not_duplicate`
  ```
  2 passed, 7 deselected in 0.05s
  ```
- [x] 每日 `dedup.main()` 重跑結果不變 -> verify: `cd backend && uv run pytest tests/test_dedup_db.py -q`
  ```
  1 passed in 1.23s
  ```
- [x] 跑一次去重，PR 本文列出變動的 id（供還原）-> verify: `cd backend && uv run python -m app.features.scholarships.dedup`
  變動 13 筆（原本都是空白，#2789 原本指向 #2544）：84→6155、2385→17、2466→69、2467→36、2483→414、2516→108、2538→171、2544→171、2789→171、3898→2、6035→2、6131→29、6141→49。看得到的卡 322→311。再跑一次：
  ```
  966 筆獎學金，其中 24 筆是重複：…
  這次變動 0 筆（id：原本 → 現在）：
  ```
- [x] PR 2 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  本機（2026-12-21）：
  ```
  FAILED tests/test_unreachable_db.py::test_three_failed_days_on_the_real_database
  1 failed, 585 passed, 2 warnings in 15.00s
  All checks passed!
  Success: no issues found in 145 source files
  ```
  這 1 個失敗在 origin/main 的程式碼上也一樣失敗（依賴本機資料庫的到期來源），和去重無關；以 CI 結果為準。
  CI（PR #129，run 50828435409）：
  ```
  backend	pass	58s
  frontend	pass	1m46s
  pr-policy	pass	7s
  ui	pass	48s
  ```

### PR 3：Claude 一次性人工找官網

- [x] 動工前再問使用者一次（決定 1B）-> verify: 對話紀錄
  ```
  使用者（main chat 2026-12-22）：B，你做一次只看連結
  ```
- [x] 名單 `backend/data/leads/2026-12.csv`：線索卡與提及每筆都有結果與理由、格式正確 -> verify: `cd backend && uv run pytest tests/test_leads.py -q`
  ```
  1 passed in 0.01s
  ```
- [x] `leads add` 只加 `added`、重跑不重複、不動已排除的來源 -> verify: `cd backend && uv run pytest tests/test_leads_db.py -q -k add`
  ```
  1 passed, 2 deselected in 0.05s
  ```
- [x] `--dry-run` 不寫入，印筆數與預估費用 -> verify: `cd backend && uv run pytest tests/test_leads_db.py -q -k dry_run`
  ```
  1 passed, 2 deselected in 0.13s
  ```
- [x] `leads missing` 列出名單裡還沒有的提及 -> verify: `cd backend && uv run pytest tests/test_leads_db.py -q -k missing`
  ```
  1 passed, 2 deselected in 0.31s
  ```
- [x] 名單涵蓋全部提及 -> verify: `cd backend && uv run python -m app.features.scholarships.leads missing`
  ```
  名單裡還沒有的提及：0 個
  ```
- [x] 預估費用 -> verify: `cd backend && uv run python -m app.features.scholarships.leads add data/leads/2026-12.csv --dry-run`
  ```
  （dry-run，沒有寫入）要新增 36 個來源（一般網頁 36、PDF 0）
  預估第一次抽取費用：NT$14.76（一般網頁平均 NT$0.41、PDF 平均 NT$6.21）
  ```
- [x] PR 3 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```
  597 passed, 2 warnings in 12.80s
  All checks passed!
  Success: no issues found in 146 source files
  ```

#### PR 3 結果（2026-12-22）

對象：主角頁的 291 次提及扣掉對到封存卡的 79 次，剩 212 次，加上 21 張線索卡。同一頁同名的合併後是 **220 筆**，其中 74 筆已有卡而且本站就是主辦單位，記為 `linked`。真正要找官網的是 **146 筆**：

| 結果 | 筆數 |
| --- | --- |
| `not_eligible` 台灣人不能申請或已停辦 | 69 |
| `added` 要加的新官網 | **36** |
| `linked` 官網已是來源、就是本頁、或和名單另一列同一頁 | 14 |
| `fetch_failed` 打不開或被擋 | 13 |
| `mismatch` 連結不是這個獎學金的官網 | 12 |
| `no_link` 頁面上沒有通往官網的連結 | 2 |

費用：36 × NT$0.41 ＝ **約 NT$14.76**；用混合平均 NT$0.65 算約 NT$23.40。

執行時發現、會影響後續的 4 件事：

1. **要先合併、主目錄更新到新的 main，才能正式加來源**：背景程式跑主目錄的程式，舊程式不認得 `discovery=lead`，讀到就會出錯。
2. **有 5 張舊卡的內容和 `key` 對不上**（#6141、#2538、#2463、#4802、#3830）：後來的抽取把別的獎學金寫進同一張卡，例如 Catalyst 的卡現在是 Aspire。這次把它們當成「沒有卡」重新判斷；卡片本身沒有改。
3. **抽取後去重不會把剩下的線索卡全部指過去**：使用中的線索卡 21 張，重跑 `dedup` 會指過去 3 張（#2483、#3898、#6035）。其餘 18 張維持不顯示；其中 5 張有找到官網（#2500、#2534、#2551、#4806、#5680），但 4 張是「綁學校」，去重只在同一所學校的網域內比，線索卡在學程網站上所以對不到。新的官網卡會自己顯示，不受影響。
4. **Geekess（LSI）抽完要看一眼**：提供者若抽成 Geeks Ltd，規則會判成線索卡而不顯示，要用 `scope set <id> school` 改回來。

#### 給第 2 題的觀察（是否改提示詞，讓外部資助也成為線索；留給使用者決定）

- 這次提到的外部資助（政府、基金會、公司，不是學校自己的）約 51 種：要加的只有 4 種（教育部歐盟獎學金、Deutschlandstipendium、Stipendium Plus、NFU Mutual），2 種早就是來源（Chevening、Eiffel），約 25 種寫明台灣人不能申請，其餘約 20 種連結打不開或不對。
- 要加的 36 個裡，32 個是大學自己的獎學金；這些不改提示詞也抓得到。
- 改提示詞的好處：偶爾會找到像教育部歐盟獎學金這種很適合的。代價：提示詞改版後要重抽所有網頁（花錢），而且多出來的提及大多是台灣人不能申請的。

合併後（要使用者同意花費，不在 PR 內）：

- [ ] 主目錄更新到有這個 PR 的 main 後，正式加來源 -> verify: `cd backend && uv run python -m app.features.scholarships.leads add data/leads/2026-12.csv`
- [ ] 抽取完成後重跑去重，列出還沒指過去的線索卡 -> verify: `cd backend && uv run python -m app.features.scholarships.dedup`
- [ ] 使用者決定第 2 題（是否改提示詞讓外部資助也成為線索）-> verify: 對話紀錄

### PR 4：API＋詳細頁

（issue #127、PR #130；2026-12-21）

- [x] 列表排除 `off_site`、`tie` 篩選、`tie_owner` -> verify: `cd backend && uv run pytest tests/test_scholarship_labels_db.py -q -k tie`
  ```
  3 passed, 2 deselected, 1 warning in 2.00s
  ```
- [x] 詳細頁 `siblings` 同校／同學程；`off_site` 卡導向代表或 404 -> verify: `cd backend && uv run pytest tests/test_multi_scholarship_db.py -q`
  ```
  12 passed, 1 warning in 1.16s
  ```
- [x] 詳細頁「同校／同學程的其他獎學金」可點、型別重產、建置、截圖 -> verify: `cd frontend && npm run gen:api && npm test -- ScholarshipDetail && npm run build`
  ```
  🚀 openapi.json → src/api/schema.d.ts [104.6ms]
        Tests  13 passed (13)
  ✓ built in 339ms
  ```
  gen:api 後 `git status` 沒有變更（型別已是最新）。截圖：`.screenshots/pr-130/`（#6135 同校、#5679 同學程、#3898 線索卡換成 #2；訪客模式，沒有評分與個人資料）。
- [x] PR 4 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app && cd ../frontend && npm test && npm run build`
  ```
  FAILED tests/test_unreachable_db.py::test_three_failed_days_on_the_real_database
  1 failed, 587 passed, 2 warnings in 23.05s
  All checks passed!
  Success: no issues found in 145 source files
   Test Files  12 passed (12)
        Tests  67 passed (67)
  ✓ built in 293ms
  ```
  唯一失敗和這次無關：測試拿本機資料庫第一個來源（#24887，`enabled=False`、`status=rejected`）來排程，本機資料造成；這個 PR 的程式只改 `api.py`，該測試沒用到。CI 結果見 PR。

PR 4 Agent 自行決定：

1. 「導向代表」做法：API 直接回代表卡的內容（`id` 不同），前端看到 `id` 和網址不同就用 `replace` 換網址；不用 HTTP 307（前端 fetch 會自動跟過去，但網址不會變）。代表本身也是線索卡時回 404。
2. `tie_owner`：綁學校用提供者（來源名稱多半是獎學金名，不是校名，2026-12-21 唯讀查本機確認）；綁學程用來源名稱；跟人走用提供者；不確定不寫。
3. 國家選單（`listed_countries`）與 0 筆建議的筆數（`count_alone`）也排除線索卡，和列表同一個範圍；選了 `tie` 也算自己選了篩選，0 筆時不記成搜不到的字。
4. 同校 `siblings` 不限 `tie`，同網域組看得到的卡都列；跟人走、不確定的卡沒有 `siblings`。先用「網址含網域」在資料庫粗篩，再用 `scope.school_domain` 精確比對。
5. 詳細頁同校卡的連結不帶 `fromList`，按「回列表」直接到列表頁。

### PR 5：列表標籤與篩選＋截圖

（issue #135、PR #136；2026-12-22）

- [x] 卡片白話標籤、`unclear` 不顯示 -> verify: `cd frontend && npm test -- ScholarshipList`
  ```
   Test Files  1 passed (1)
        Tests  7 passed (7)
  ```
- [x] 篩選「可帶去多所學校／只限學校／只限學程」-> verify: `cd frontend && npm test -- ScholarshipList`
  ```
   Test Files  1 passed (1)
        Tests  8 passed (8)
  ```
  用本機資料在 Chrome 實際按過（關掉「只看開放中」）：3／107／190 筆，和 API 的筆數一致；手機寬度沒有水平捲軸。
- [x] 截圖（不含評分理由與個人資料）-> verify: `cd frontend && node scripts/screenshot.mjs --pr 136 http://127.0.0.1:8001/scholarships`
  ```
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-136/scholarships-desktop.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-136/scholarships-desktop-dark.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-136/scholarships-mobile.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-136/scholarships-mobile-dark.png
  ```
  用 8001 不用 8000：8000 跑的是 main checkout 的網頁，拍不到這個分支。
- [x] PR 5 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app && cd ../frontend && npm test && npm run build`（各段分開跑）
  ```
  593 passed, 2 warnings in 13.34s
  All checks passed!
  Success: no issues found in 145 source files
   Test Files  12 passed (12)
        Tests  69 passed (69)
  ✓ built in 449ms
  ```

PR 5 Agent 自行決定：

1. 三顆鈕放在篩選第二排，標題寫「可以用在哪裡」；手機上和國家、日期一起收在「更多篩選」（沿用 ADR-106），第一排不會變長。
2. 三種一次只能選一種（API 的 `tie` 只收一個值），再按一次取消；網址參數名稱和 API 一樣用 `tie`。
3. 標籤寫在共用的卡片元件，所以首頁的卡片也會顯示。沒有單位名稱時只寫標籤，不留「・」。

### 收尾

- [ ] ADR-164 追加到 `docs/adr.md` -> verify: `grep -n "^### ADR-164" docs/adr.md`
- [ ] 更新 `docs/progress.md` 與 `docs/architecture/README.md` 的資料表圖 -> verify: `grep -n "issue #102" docs/progress.md`

## 需要核准的項目

| 門檻 | 內容 | 規模 | 可逆性 |
| --- | --- | --- | --- |
| 1 資料表遷移 | `scholarships` 加 `tie`、`off_site`（`official_lookups` 2026-12-22 取消） | 1 次遷移（PR 1） | 可回頭（`alembic downgrade`） |
| 5 花錢 | 新官網來源第一次抽取（快篩取消） | 見「PR 3 結果」；寫入前要使用者同意 | 可回頭（來源可停用；花掉的錢不行） |
| 2 大量改資料 | `duplicate_of` 8–11 筆、`off_site=true` 19–29 筆；新增來源最多 276 個（預期 < 100） | 見上 | 可回頭（改回程式重跑去重；來源可停用） |
| 8 全專案規矩 | ADR-164（修改 ADR-048、108／152、149） | — | 中等 |

## Agent 自行決定

1. 計畫檔放 `docs/scholarship-scope-plan.md`，照專案計畫檔慣例。
2. `tie` 用文字欄位＋固定 4 個值（不用 PostgreSQL ENUM），跟 `sources.kind` 一樣，之後加值不用遷移。
3. 「先不顯示」用獨立欄位 `off_site`，不用 `status`：`status` 管的是「這一屆還有沒有開」（ADR-114），兩件事混在一起會讓封存邏輯變難懂。
4. 找官網紀錄另建 `official_lookups` 表，不塞進 `extracted` JSONB：背景工作要冪等（AGENTS.md 程式規範），需要用網址＋雜湊查詢；也方便列出「為什麼沒加」。
5. 新來源的 `discovery` 用新值 `lead`，不另加欄位；文字欄位不用遷移。
6. 找連結放寬成「連結文字含名稱」或「連結在引用原文的段落裡」：實測只看連結文字時 36% 找不到；這仍符合決定 6（只用頁面上的連結）。
7. 快篩回「看不出來」時當成可能：一句原文常不寫國籍；漏掉比多抽一個（< NT$0.5）代價大。
8. 每天最多加 20 個新來源，避免 backfill 一次排滿每日檢查。
9. 網域分組不加 `tldextract` 套件（加套件是門檻 6），用小清單處理 `.ac.uk` 這類兩段尾碼。
10. 卡片標籤的單位名稱用 `provider` 原文（英文），不翻成中文：目前沒有中文單位名稱資料，翻譯要另花 AI。
11. 「不確定」在列表不顯示標籤，只在 `scope report` 給使用者看。
12. 詳細頁 `siblings` 最多 20 張（Royal Holloway、Sussex 這類一頁 6 張以上，夠用）。
13. 「同頁其他獎學金」的純文字清單（沒有卡的 116 次提及）不再顯示：它們會走找官網流程，找到就變成可點的卡；找不到的按決定 4 不顯示。
14. （PR 1）「學程網站」用 `sources.discovery = 'catalogue'` 判斷，不寫死 `parent_id = 1`：本機資料兩者完全相同（238 個來源），但測試資料庫裡的來源 id 不固定。
15. （PR 1）外部單位與學校用關鍵字清單判斷（`scope.py` 的 `EXTERNAL`、`SCHOOL`）；外部清單含常被學校網頁介紹的計畫名（INFN、DAAD、UFA、Fulbright、Chevening、Commonwealth、COLFUTURO、Aziz）。新網頁出現沒列到的單位時會落到「綁學校」或「綁學程」，看 `scope report` 再補。
16. （PR 1）網域分組不列國家尾碼清單，改用通用規則：最後一段是兩字母國碼、倒數第二段是 `ac/co/edu/org/gov/com/net` 就保留三段（本機資料有 ac.uk、edu.pl、ac.be、ac.rs、ac.za、ac.ke、edu.tw）。
17. （PR 1）`scope set` 的 `off_site`：只有選「跟人走」且來源不是政府／機構官網時為 `true`；選「綁學校」「綁學程」都是 `false`（學校頁或學程網站就是真正來源，決定 5）。
18. （PR 1）`scope report` 先回填再統計（計畫寫「回填並印出」）；抽取存檔時在 `extract.save()` 最後判斷新卡，涵蓋所有存檔路徑。
19. （PR 2）綁學程分身只比使用中的非主角卡：照計畫原文比所有卡，會多改 8 張封存卡，其中 #3748「Erasmus+ grant for student exchange」金額剛好等於學程主角，是誤判；封存卡本來就不顯示，不比較少誤判。
20. （PR 2）金額比「去掉括號條件後的項目集合」而不是整串字：#6131/#29、#6155/#84 是同一個獎學金，只差括號裡的條件或項目順序；在使用中的卡上，這樣放寬沒有多抓到其他卡。
21. （PR 2）「兩張都沒金額＋截止日相同」也算分身：只為了 #6141→#49（看過抽取原文：同一批快照、同樣 24 名、同截止日）；全部 966 張卡只有這一對符合。
22. （PR 2）跟人走線索卡不建 `official_lookups`（遷移是門檻 1），改用名稱核心字包含：官網卡只取使用中、`off_site=false` 的跟人走卡（目前 3 張：#2、#311、#414），範圍小、誤判風險低；只比「線索 ⊂ 官網」單向，避免 `NL Scholarship`（核心字 `nl`）這種短名字反向包含一堆。
23. （PR 2）既有「網址」「提供者＋名稱」規則的比對鍵加上 `tie`（不同類型不合併）；綁學校再加網域組（`scope.school_domain`）。`tie` 還沒判斷（空白）的卡自成一類，維持舊行為。
24. （PR 2）#6155→#84 的方向：#84（主角）已封存、#6155 使用中，依既有「使用中優先當代表」規則，結果是 #84 的 `duplicate_of` 指向 #6155；列表效果相同（#84 本來就不顯示）。
25. （PR 3）指令放 `app/features/scholarships/leads.py`，和 `scope`、`dedup` 放一起，不放 `sources/`：列出提及要讀獎學金資料表。
26. （PR 3）`leads add` 不動別的方式加過的來源：瑞典 SI（#5901）以前因國籍排除，照 `seed.py` 直接 upsert 會重新核准。比對用 `normalize_url`，只差結尾 `/` 也算同一個。
27. （PR 3）原文就寫明限定別國國籍的，連結打不開也記 `not_eligible`：結論不會因為打開網頁而改變。
28. （PR 3）同一個獎學金在別的線索頁有連結時，用那個連結（教育部歐盟獎學金：TELME 頁只有文字網址，EMLex 頁有連結；Paris-Saclay：SERP 頁沒有、QUARMEN 頁有）。仍符合決定 6「只從提到它的網頁上的連結找」。
29. （PR 3）已截止但官網還在的照樣加（例如 Future Me、ESPS）：資格符合就加，開放與否由既有的截止日邏輯處理。
