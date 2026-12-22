# 計畫：領域分類對照表——搜「AI」只找 AI 相關的獎學金

> 使用者 2026-12-22 選 A（程式對照表）：「用程式對照表」。核准原話（2026-12-22）：「領域分類計畫可以」

## 1. 問題

訪客搜「AI」得到 53 筆，真正相關的約 10 筆，第一筆排第 13。原因：
1. 搜尋把「ai」當子字串比對，sust**ai**nable（33 筆）、w**ai**ver（9 筆）都算。
2. AI 抽取時已經填了「領域」（`Scholarship.fields`，英文、自由填寫），但沒有固定分類：訪客可見 322 筆裡有 490 種寫法（全部資料 773 種），同一件事寫法不同（AI／Artificial Intelligence）。
3. 縮寫沒有對應全名；#115 的 `FIELD_WORDS` 只處理中文詞（人工智慧、資工…）。

## 2. 設計

### 2.1 分類清單（23 類，一筆獎學金可以有多類）

| 分類 | 會對到的英文寫法（例） | 搜尋時認得的說法（例） |
| --- | --- | --- |
| 人工智慧 | artificial intelligence、AI、machine learning、computer vision、robotics | AI、人工智慧、機器學習、ML、電腦視覺、機器人 |
| 資訊工程 | computer science、informatics、software、cybersecurity、IT | 資工、資訊、電腦科學、CS、軟體、資安 |
| 資料科學與分析 | data science、statistics、analytics、big data | 資料科學、數據、統計、分析、DS |
| 商管 | business、management、MBA、marketing、entrepreneurship、logistics | 商管、管理、企管、MBA、行銷 |
| 財金與會計 | finance、accounting、banking | 財金、金融、會計 |
| 經濟 | economics | 經濟 |
| 法律 | law、legal、human rights | 法律、法學、LLM |
| 電機電子 | electrical、electronic、telecommunications、photonics | 電機、電子、通訊、光電 |
| 機械與航太 | mechanical、aerospace、automotive、mechatronics | 機械、航太、汽車 |
| 土木建築 | civil、architecture、urban、construction | 土木、建築、都市 |
| 化學與化工 | chemistry、chemical engineering、catalysis | 化學、化工 |
| 材料 | materials、nanotechnology、polymer | 材料、奈米 |
| 物理與天文 | physics、astronomy、nuclear、quantum | 物理、天文、量子 |
| 數學 | mathematics、applied mathematics | 數學 |
| 生命科學與生技 | biology、biotechnology、life sciences、neuroscience | 生物、生技、生科 |
| 醫藥與公衛 | medicine、health、public health、pharmacy、nursing | 醫學、醫藥、公衛、藥學、護理 |
| 環境永續與能源 | environmental、sustainability、energy、climate、marine | 環境、永續、能源、氣候、海洋 |
| 農林食品 | agriculture、food、forestry | 農業、食品、林業 |
| 社會科學 | social sciences、political science、international relations、psychology、development | 社會科學、政治、國際關係、心理 |
| 人文與藝術 | history、languages、cultural studies、philosophy、arts、design | 人文、歷史、語言、文化、藝術、設計 |
| 教育 | education、teaching | 教育 |
| 傳播媒體 | media、journalism、communication | 傳播、新聞、媒體 |
| 工程（綜合） | 凡是寫了 engineering 的（Mechanical Engineering 也算，另外再加機械與航太）；technology、STEM 單獨出現時 | 工程 |

### 2.2 對照表怎麼運作

1. 新檔 `backend/app/features/scholarships/field_tags.py`：每類一組「英文關鍵字規則」（整個字比對，不分大小寫），再加一張「例外表」處理規則判斷錯的寫法。公開函式 `tags_for(fields: list[str]) -> list[str]`。
2. 分類**不存進資料庫**，每次用 `fields` 算（資料不到 1,000 筆）→ 沒有 migration、不改提示詞、不重抽、不呼叫 AI。
3. 新抓到的獎學金：AI 照舊填 `fields`，程式自動換成分類；規則都對不到的寫法列在工作台（2.4）。

### 2.3 搜尋

1. `search_words.understand` 先認國家、學位（#115），再認分類說法（2.1 第三欄，含縮寫）；認到的字從搜尋字拿掉，變成「分類篩選」：只留有這個分類的獎學金。
2. `FIELD_WORDS`（#115）併進分類清單，不再另外維護一份。
3. 剩下沒認出來的字照舊做關鍵字比對，但 **3 個字母以內的英文改成整個字相符**（例如沒有列在表裡的縮寫，不會再配到單字中間）。
4. API 的 `understood` 回傳認到的分類（中文名稱），前端照 #115 的方式顯示。
5. 排序：名稱裡有這個說法的排前面，其他照原本順序。

### 2.4 工作台：還沒分類的寫法

紀錄頁（#119 搜不到排行旁邊）加一個區塊「還沒分類的領域寫法」：寫法、出現幾筆。只有管理員看得到（訪客打 API 回 401、非管理員 403，跟工作台其他 API 一致，見第 9 節第 5 點）。

### 2.5 邊界情況

- `fields` 是空的（訪客可見 107 筆，多半是不限科系）：沒有分類，分類搜尋不會出現。
- 一個寫法對到多類，例如 data science → 資料科學與分析＋人工智慧？→ 只照規則，例外表調整；PR 附全表給使用者檢查。
- 搜「AI 德國」：分類＋國家兩個篩選同時套用。
- 搜「sustainable」：4 個字母以上，照舊子字串比對。

### 2.6 預估結果（唯讀原型，規則版）

| 項目 | 數字 |
| --- | --- |
| 有填領域的獎學金（全部資料） | 442 筆，規則可分類 424 筆（96%） |
| 規則對不到的寫法 | 168 種（多半只出現 1 次，例如 european studies、stem、immunology），實作時補規則或例外表 |
| 搜「AI」 | 53 筆 → 約 16 筆，全部是 AI 相關（AISS、EMILDAI、DEAI、MAIA、JEMARO…） |

## 3. 改錯怎麼辦

1. 每類規則有「應該對到」和「不應該對到」的測試，例子取自真實寫法（例如 sustainable 不能算人工智慧、art 不能配到 artificial）。
2. PR 附**全部寫法的對照表**（寫法／出現幾筆／分類），使用者可以逐行看；另附搜「AI」「資工」「商管」「法律」「德國 碩士」改前改後的筆數與前 10 名。
3. 分類是即時算的，不寫資料庫：改錯只要改規則或例外表，不用還原資料；`git revert` 就回到原本。
4. 現有搜尋測試（國家、學位、#115 的例子）必須全部照舊通過。

## 4. 不做的事

- 列表的分類篩選按鈕、卡片上顯示分類：之後另外計畫。
- 用 AI 幫沒填領域的 107 筆補分類（要花錢）。
- 工作台的語意搜尋不改。
- 不改提示詞、不重抽、沒有 migration。

## 5. Agent 自行決定

1. 用「關鍵字規則＋例外表」而不是 773 種寫法一行一行列：新寫法大多能自動分類，工作台待補的會少很多；PR 仍附逐行全表給使用者檢查。
2. 分類即時算、不存資料庫：資料量小，省掉 migration 與回填。
3. 3 個字母以內的英文整個字相符：避免沒列在表裡的縮寫再出現「ai 配到 sustainable」。

## 6. 要追加的 ADR

ADR-165：獎學金領域用固定分類（23 類），由程式對照表從 AI 填的 `fields` 算出，搜尋用分類比對；新寫法由工作台列出後人工補表。

## 7. 測試對象

| 行為 | 測試檔 |
| --- | --- |
| `tags_for` 規則與例外 | 新 `backend/tests/test_field_tags.py` |
| 搜尋字認出分類說法與縮寫、和國家學位一起拆 | `backend/tests/test_search_words.py`（#115 的檔案） |
| 列表 API 用分類篩選、短英文整個字相符、舊搜尋照舊 | #115 的列表搜尋 API 測試檔 |
| 還沒分類的寫法：管理員看得到、訪客 401 | 新 API 測試＋前端紀錄頁測試 |

## 8. 檢查清單

- [x] `tags_for`：artificial intelligence／AI／machine learning 對到人工智慧；sustainable 不算；一個寫法可以多類 -> verify: `cd backend && uv run pytest tests/test_field_tags.py -q`
  ```
  31 passed in 0.10s
  ```
- [x] 23 類各至少一個「應該對到」與一個「不應該對到」的真實寫法 -> verify: `cd backend && uv run pytest tests/test_field_tags.py -q`
  ```
  31 passed in 0.10s
  ```
- [x] 搜尋字認出分類說法與縮寫（AI、ML、CS、資工、商管），從搜尋字拿掉；「AI 德國碩士」拆成分類＋國家＋學位 -> verify: `cd backend && uv run pytest tests/test_search_words.py -q`
  ```
  16 passed in 0.04s
  ```
- [x] `FIELD_WORDS` 併進分類清單後，#115 原本的中文領域例子照舊通過 -> verify: `cd backend && uv run pytest tests/test_search_words.py -q`
  ```
  16 passed in 0.04s
  ```
- [x] 列表 API：搜「AI」只回有人工智慧分類的獎學金，不含名稱只有 sustainable 的 -> verify: `cd backend && uv run pytest -q -k search`
  ```
  59 passed, 588 deselected, 1 warning in 3.60s
  ```
- [x] 3 個字母以內的英文整個字相符；4 個字母以上照舊子字串 -> verify: `cd backend && uv run pytest -q -k search`
  ```
  59 passed, 588 deselected, 1 warning in 3.60s
  ```
- [x] `understood` 回傳分類名稱，前端顯示 -> verify: `cd frontend && npm test`
  ```
  Tests  71 passed (71)
  ```
- [x] 還沒分類的寫法：管理員 API 回寫法與筆數、訪客 401；紀錄頁顯示 -> verify: `cd backend && uv run pytest -q -k unmapped` 與 `cd frontend && npm test`
  ```
  2 passed, 645 deselected, 1 warning in 0.56s
  Tests  71 passed (71)
  ```
- [x] 對目前 DB 產生全部寫法對照表與搜尋改前改後報告，附在 PR -> verify: `cd backend && uv run python -m app.features.scholarships.field_tags report`
  ```
  搜「AI」改前 53 筆 → 現在 16 筆；「資工」18 → 35；「商管」43 → 30；「法律」15 → 15；「德國 碩士」61 → 61
  全部寫法：773 種，還沒分類 3 種
  ```
- [x] ADR-165 追加到 `docs/adr.md` -> verify: `grep -n "ADR-165" docs/adr.md`
  ```
  803:### ADR-165 獎學金領域用固定 23 類，由程式對照表算出（#134，使用者 2026-12-22 選 A「用程式對照表」）
  ```
- [x] 全部檢查通過 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm ci && npm run build && npm test && npm run test:scripts`
  ```
  後端（合併 main #133 後）：655 passed, 2 warnings in 14.11s；ruff All checks passed!；mypy Success: no issues found in 147 source files
  前端：✓ built；Tests  72 passed (72)；test:scripts tests 77 / pass 77 / fail 0
  ```


## 9. 實作中的修正

1. 工程（綜合）：原本只給「沒有更細分類」的寫法。但這樣搜「工程」會找不到 Mechanical Engineering、Electrical Engineering（#115 時搜「工程」有 72 筆），所以改成凡是寫了 engineering 的都算，可以同時有更細的分類；分類名稱與數量不變。
2. 搜尋字拆解多分一個欄位：`tags`（認出的分類）、`keywords`（再拿掉領域說法後要做關鍵字比對的字），`q` 維持 #115 的意思（留在搜尋框的字，領域說法還在裡面）。原因：前端會把 `q` 寫回網址，畫面上沒有分類的篩選按鈕，如果把「AI」也拿掉，搜「AI 德國」就會變成只篩德國。
3. 和領域說法連在一起的中文不當關鍵字（「應用數學」的「應用」、「資工系」的「系」），否則拿去比對英文資料一定是 0 筆；認出更細的領域時不再另外要求工程（綜合）（「機械工程」＝機械與航太）。
4. 認出兩個以上分類時要同時符合（「AI 法律」只列兩類都有的），和國家、學位的篩選一致。
5. 訪客打「還沒分類的寫法」API 回 401（非管理員 403），不是 404：原計畫寫 404「跟工作台其他 API 一致」，但其他工作台 API 依 ADR-154 都回 401／403；使用者 2026-12-22 選 A「回 401／403」。
