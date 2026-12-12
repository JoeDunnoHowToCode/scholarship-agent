# RAG 改版：實作計畫（2026-11-28）

狀態：**草稿，等你核准**。核准前不動程式。

- 軌道：Everything else → Gate 1–3（照專案 `CLAUDE.md`：直接在 `main` 提交、推上 `origin/main`，不開分支與 PR）
- 範圍：ADR-121–139（`docs/adr.md`），說明在 `docs/rag-decisions.md`
- 不在這次決定：C2 段落大小、R2 取幾段、R4 重排序、R6 問句改寫。段 9 的評估數字出來後，再照 `docs/decision-format.md` 問你

## 0. 一句話

先做出量得到檢索、路由、生成好壞的評估工具，量一次「改之前」的數字；再依序改索引、檢索、回答、路線、名稱對應、搜尋框；最後量「改之後」，並校準兩個門檻。

## 1. 你的決定（11-24 到 11-28）

| 題 | 選擇 | ADR | 在哪一段做 |
| --- | --- | --- | --- |
| E1 評估題目 | AI 從段落出約 100 題，加上你寫約 20 題 | 138 | 段 2 |
| E2 指標 | 檢索、路由、生成三層都量 | 121 | 段 2、段 9 |
| E3 問答紀錄 | 存在本機 | 122 | 段 1 |
| C3 前後段 | 回答時附上前後段 | 123 | 段 4 |
| C4 大表格 | 整張留著，交給 AI 前只挑相關的列 | 124 | 段 4 |
| C5 雜訊段落 | 維持現狀 | 125 | 不用改（段 2 出題時避開） |
| I2 主題標籤 | 拿掉 | 126 | 段 3 |
| I3 段落標題 | 加上來源名稱 | 127 | 段 3 |
| I4 搜尋用的向量 | 搜尋改用段落；名稱對應仍用獎學金向量 | 139 | 段 8 |
| M1 嵌入模型 | 維持 | 128 | 不用改 |
| R1 關鍵字搜尋 | AI 產生英文關鍵字＋全文搜尋＋RRF | 129 | 段 4 |
| R3 相似度門檻 | 絕對門檻，評估後校準 | 130 | 段 4 寫程式、段 9 設數字 |
| R5 向量索引 | 不建 | 131 | 不用改 |
| P2 新路線 | 篩選後搜尋 | 132 | 段 6 |
| P3 名稱對應 | 別名與縮寫＋校準門檻 | 133 | 段 7、段 9 |
| P4 agent | 維持路由 | 134 | 不用改 |
| G1 引用 | 每個引用附逐字原文，程式核對 | 135 | 段 5 |
| G2 整份文件 | 設長度上限，超過就改成語意搜尋 | 136 | 段 6 |
| G3 找不到 | 答案加 `found` 欄位 | 137 | 段 5 |

## 2. 查證過的事實（11-28）

| 項目 | 結果 |
| --- | --- |
| 段落 | 9,539 段，來自 247 個來源；超過 3,000 字的表格有 10 個 |
| 表格的格式 | 一列一行，每行以 `\|` 開頭（`documents/chunking.py:70`、`:105`）；第一行當表頭 |
| 沒有段落的獎學金 | 使用中的有 1 筆沒有來源、1 筆有來源但沒有段落；段 8 之後，這 2 筆在語意搜尋裡找不到，只能用關鍵字找到 |
| 段落向量要不要重算 | 用（`content_hash`, `embed_model`）判斷（`search/plan.py:20`）；`content_hash` 只算內文。標題改了不會重算，所以段 3 要加 `embed_hash` |
| 段落 id | `index_source` 先刪掉再重新寫入（`search/index.py:140`），每次重建索引 id 都會換。評估的正解和問答紀錄都不能存段落 id |
| 主題欄位 | 只有 `search/index.py`、`search/ask.py`、`search/plan.py`、`search/models.py` 用到 |
| `find` | 搜尋框的語意部分（`scholarships/api.py:267`）和終端機指令會用到 |
| 名稱對應 | `ask.py:90` 的 `resolve`：名稱正規化後比對文字，只有一筆就採用；否則比獎學金向量，取前 3 筆，最像的 ≥ 0.75 就採用 |
| 引用核對 | `documents/checks.py:18` 的 `quote_in_source(quote, source)` |
| 評估程式的慣例 | `evaluation/run.py`：原始結果放 `backend/data/eval/`（`.gitignore` 已排除），只把數字的報告放進 `docs/eval/` |
| 使用者 id | `profiles/service.py:13` 的 `CURRENT_USER_ID = 1` |
| 網頁的路線名稱 | `frontend/src/pages/Ask.tsx:12` 的 `ROUTE_NAMES` |
| 抽取會不會跟著重抽 | 這次不改 `chunking.py`，抽取的關聯指紋（`relevance.py:40`）不變，**不會觸發重抽** |

## 3. 分段與順序

```
段 1 問答紀錄 ─┐
段 2 評估工具＋基準線 ─▶ 段 3 索引 ─▶ 段 4 檢索 ─▶ 段 5 回答 ─▶ 段 6 路線 ─▶ 段 7 名稱 ─▶ 段 8 搜尋框 ─▶ 段 9 校準＋改版後評估 ─▶ 段 10 收尾
```

- 段 2 一定要排在段 3 前面：段 3 會重算全部向量，之後就量不到「改之前」的檢索數字了。
- 段 4 到 8 的順序依「先改共用的零件」排：段 4 的關鍵字給段 4 的挑表格列用，段 5 的 `found` 給段 6 的上限用。
- 你寫 20 題和段 3–8 同時進行，不互相等待。題目在段 3 開始前寫好，就一起量基準線；來不及的話，路由與生成只有改版後的數字（記在報告裡）。

## 4. 設計草圖

### 段 1：問答紀錄（ADR-122）

**資料表 `qa_logs`**（`features/search/models.py`；遷移手寫，先套用再改程式）

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| id | bigint | |
| user_id | bigint | 必填（ADR-021） |
| asked_at | timestamptz | |
| question | text | 可能含個人資料，只存在本機 |
| classified | jsonb | AI 的分類原樣（`Route.model_dump()`） |
| route | text | 實際走的路線 |
| notes | jsonb | 改走其他路線的說明 |
| retrieved | jsonb | 每段 `{source_id, snapshot_id, position, similarity}`，不存段落 id（重建索引會換） |
| answer | text, null | |
| found | bool, null | 段 5 之後才有值 |
| citations | jsonb | 引用的編號（段 5 之後含原文與核對結果） |
| cost_usd | numeric | 這一題的 AI 費用 |

**介面**
- `AskResult` 加 `retrieved: list[Retrieved]`，semantic 這類路線把實際交給 AI 的段落記下。
- `search/log.py`：`save_log(session, user_id, question, result, cost_usd) -> QaLog`。
- 只在 `search/api.py` 的 `ask_question` 寫紀錄。終端機指令和評估程式直接呼叫 `ask()`，不留紀錄，評估才不會混進真實問題。
- 寫紀錄失敗不影響回答：記錄錯誤，照樣回傳答案。

**邊界情況**
- AI 呼叫失敗（503）的題目不記。
- filter 路線沒有答案也沒有段落：`answer`、`found` 留空，`retrieved` 是空清單。

### 段 2：評估工具與基準線（ADR-138、121）

**放在哪裡**：`features/search/evaluation/`（新資料夾），不放在現有的 `features/evaluation/`。現有的那個是抽取用的；放在 search 底下，不會多出新的跨功能 import（架構文件 PR 的 import 規則只允許現有的 53 條）。

**檔案（全部在 `backend/data/eval/rag/`，不進 git）**
- `questions-ai.json`：AI 出的題目，每題 `{id, question, source_id, quote, reference_answer}`
- `questions-mine.json`：你寫的題目，每題 `{id, question, route, scholarship, source_id, quote, reference_answer}`。`scholarship` 可以是 `null`，代表「不該對到任何一筆」，用來校準名稱門檻
- `runs/<日期>-<標籤>/`：每次執行的原始結果
- 報告：`docs/eval/<日期>-rag-<標籤>.md`，只有數字，進 git

**正解怎麼比對**：一段算正解 ⇔ 它的 `source_id` 相同，而且 `quote_in_source(quote, 段落內文)` 成立。重建索引後仍然比得到。

**指令**

```bash
uv run python -m app.features.search.evaluation.questions --count 100 --max-cost 5   # AI 出題
uv run python -m app.features.search.evaluation.check_mine                           # 檢查你寫的題目
uv run python -m app.features.search.evaluation.run --label baseline --max-cost 10   # 跑評估、寫報告
```

**AI 出題**（`questions.py`，新提示詞 `eval-question-1`）
- 抽樣：去掉 200 字以下的段落，以及標題是雜訊的段落（Privacy Overview、Footer、Breadcrumb 這類，清單寫在程式裡）。每個來源最多 1 段，用固定的亂數種子，每次抽到一樣的。
- AI 讀一段，寫一個中文問題、一句英文原文、一個簡短的標準答案。
- 原文核對不過（`quote_in_source`）的題目直接丟掉，並計數。

**你的題目檢查**（`check_mine`）
- 每題的 `quote` 要在那個來源的某一段裡找得到；找不到就列出題號，請你修正。
- `route` 只能是合法的路線名稱。
- 這一步不呼叫 AI。

**指標**（`metrics.py`，純函式，有單元測試）

| 層 | 指標 | 用哪些題目 |
| --- | --- | --- |
| 檢索 | hit@1、hit@3、hit@8、recall@8、recall@30、MRR | 全部（約 120 題）；直接呼叫檢索函式，不走路由 |
| 檢索 | 正解段落和最像的非正解段落的相似度分布 | 全部；段 9 用來校準 R3 的門檻 |
| 路由 | 路線準確率、名稱對應準確率（含「不該對到」的題目） | 你的 20 題 |
| 生成 | 忠實度、正確度（LLM 評審，新提示詞 `eval-judge-1`，1–5 分） | 你的 20 題＋AI 題目抽 10 題 |
| 費用 | 每題平均費用 | 全部 |

- 人工抽查：評審結果寫成 `runs/<…>/spot-check.md`，挑 10 題請你打勾「評審對／不對」，再用 `--tally` 把結果補進報告（同 `evaluation/run.py` 的做法）。

### 段 3：索引改版（ADR-127、126）

**資料表**
- `chunks` 加 `embed_hash`（text, null）。遷移先套用，再改程式。
- `chunks.topics` 刪掉。順序和加欄位相反：先讓程式不再讀寫，再套用刪欄位的遷移。

**標題**
- `text.chunk_title(source_name, heading_path)` 組成 `來源名稱 > 章節 > 小節`。
- 沒有標題的段落（1,041 段）就只有來源名稱。

**要不要重算**
- `embed_hash = content_hash(標題 + "\n" + 算向量用的文字)`。
- `plan.reuse_plan` 改成用（`embed_hash`, `embed_model`）判斷；舊資料是 null，所以第一次會全部重算。
- 表格的一句說明仍用 `content_hash` 判斷能不能沿用，表格內容沒變就不重新叫 AI。

**拿掉主題**
- 刪掉 `label_topics`、`ChunkTopics`、`TopicLabels`、`Topic`、`TOPIC_VERSION`，以及 `prompts/topics/1.md`。
- `Route` 拿掉 `topic`，`chunks_for` 拿掉主題篩選。
- 路由提示詞改版成 `route-3`。

**重建**：`uv run python -m app.features.search.index --max-cost 20`，約 NT$11。

### 段 4：檢索改版（ADR-129、130、123、124）

**全文搜尋欄位**
- `chunks.search_vector`：`tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED`，加 GIN 索引。
- 遷移手寫，套用後再在模型加 `Computed`。
- 這一步只是 PostgreSQL 自己算，不花 AI 費用。

**路由多一個欄位**
- `Route.keywords: list[str]`：英文關鍵字，3–8 個。
- 路由提示詞改版成 `route-4`。

**檢索流程**（新函式 `retrieve(session, embedder, question, keywords, source_ids) -> list[Hit]`）
1. 向量：取前 30 段，各自帶相似度。
2. 門檻：`SIMILARITY_FLOOR` 設了數字的話，向量那份名單先去掉低於門檻的段落。段 9 之前是 `None`，不篩。
3. 關鍵字：`websearch_to_tsquery('english', 'a OR b OR …')`，用 `ts_rank_cd` 排序，取前 30 段。沒有關鍵字就跳過。
4. 用 `fusion.rrf` 合併兩份名單，取前 `TOP_CHUNKS`（8）段。
5. 兩份名單都是空的 → 回傳空清單。段 5 會讓這種情況直接回「找不到」，不呼叫 AI。

**前後段**（ADR-123，`neighbors.py`）
- 每個命中的段落，補上同一份快照的 `position ± 1`。
- 組成「組」：依命中名次排，組內照原文順序；相鄰或重疊的組合併。
- 交給 AI 的編號照組的順序：C1、C2……

**大表格挑列**（ADR-124，`tables.py`，純函式）
- 表格超過 3,000 字才處理：留第一行（表頭），加上含任一個關鍵字的列（不分大小寫）。
- 一列都沒對到：留表頭和前面的列，直到 3,000 字。

**交給 AI 的段落加上來源名稱**：`[C3]（Bath Merit Scholarships 的網頁）內文……`。段 6 的篩選後搜尋會混合好幾個來源，AI 要知道每一段是誰的。

### 段 5：回答改版（ADR-135、137）

**schema**

```python
class Cited(BaseModel):
    id: str     # 例如 C3
    quote: str  # 從那段資料逐字抄的一句

class Answer(BaseModel):
    found: bool          # 資料裡有沒有答案
    answer: str
    citations: list[Cited]
```

- 回答提示詞改版成 `answer-3`。
- `answer_with`：每個引用先查編號存在，再用 `quote_in_source` 核對原文。結果是 `Answered.citations: list[CheckedCitation(evidence, quote, verified)]`。
- `found=False`：不顯示出處，畫面顯示固定訊息。
- 段 4 的檢索回傳空清單：不呼叫 AI，直接 `found=False`。

**API 與網頁**
- `CitationOut` 加 `quote`、`verified`；`AskOut` 加 `found`。改完跑 `npm run gen:api`。
- 網頁
  - 每個出處顯示原文。
  - 核對不過的：答案裡的 `[C3]` 改成 `[C3 待確認]`，出處下面寫「這句在原文裡找不到，請到官網確認」。
  - `found=False`：顯示「資料裡找不到這個問題的答案」。

### 段 6：新路線與文件上限（ADR-132、136）

**篩選後搜尋**（路線名稱 `filter_search`）
- 路由提示詞改版成 `route-5`，加入這一類和例子（例如「台灣人可以申請、和人工智慧有關的碩士獎學金」）。
- 流程：
  1. 用 `filters.build_filter_query` 篩出獎學金，收集它們的 `source_id`。
  2. 用段 4 的 `retrieve` 只在這些來源裡找段落。
  3. 回答。
- 篩不到任何獎學金：`notes` 寫「條件篩不到，改成搜尋全部原文」，退回 semantic。
- 網頁的路線名稱：「依條件篩選後搜尋原文」。

**整份文件上限**
- `DOCUMENT_MAX_CHARS`：段落總長超過它，就在這份文件裡用 `retrieve` 找。
- `notes` 寫「文件太長，改成只找最相關的段落」。

### 段 7：名稱對應加別名（ADR-133）

**自動產生別名**（`aliases.py`，純函式）
- 括號裡的字，例如 `(i-MESC)`。
- 名稱裡 2–8 個字母的全大寫字。
- 中文名稱 `name_zh`。
- 全部正規化（同 `normalize_name`）。

**比對順序**
1. 別名**完全相等**，而且只有一筆 → 採用。
2. 好幾筆的別名一樣（撞名）→ 不採用，把這幾筆列成候選。
3. 都沒有 → 照現在的「文字包含」、再比向量。

**門檻**：`MATCH_THRESHOLD` 留在 0.75，段 9 校準。

### 段 8：一句話找獎學金改用段落（ADR-139）

**`find`**

```sql
-- 每個來源最像的那段，代表這個來源底下的每一筆獎學金
best = select(Chunk.source_id, min(distance)).group_by(Chunk.source_id)
select(Scholarship, best.gap) join best on source_id
where duplicate_of is null
order by gap, Scholarship.id limit :limit
```

- 共用來源的幾筆分數一樣，照 id 排在一起。
- 沒有段落的獎學金不會出現在語意結果裡；搜尋框的關鍵字部分仍找得到。
- 名稱對應、去重（`dedup.py`）、新來源的重複比對（`candidates.py`）不改，繼續用獎學金向量。

### 段 9：校準與改版後評估

- 跑 `run --label after`，報告並列「改之前」和「改之後」。
- **R3 的門檻**：看正解段落的相似度分布，取「正解漏掉 ≤ 5%」的最高門檻。
  - 數字寫進 `SIMILARITY_FLOOR`。
  - 再跑一次評估，確認 hit@8 沒有掉超過 2 個百分點。
- **名稱門檻**：用你的題目，算 0.60–0.90 每 0.05 一格的對錯數，取錯誤最少的那一格。
  - 沒有「不該對到」的題目就不校準，在報告裡說明。
- 把 C2、R2、R4、R6 需要的數字整理給你，照 `docs/decision-format.md` 問你（例如 R4 看 recall@8 和 recall@30 的差距）。

### 段 10：收尾

- `docs/progress.md` 加一段。
- 學習卡 `docs/learning/day-13-rag.md`，每段一張。
- 執行 `graphify update .`。
- 在 `docs/adr.md` 的 #58 寫上評估結果在哪。

## 5. 不在範圍內

- C2、R2、R4、R6（等段 9 的數字）
- 換切段規則（會觸發抽取重抽）
- 向量索引（ADR-131）、本機嵌入模型（ADR-128）
- 問答頁顯示「對到哪一筆獎學金」（現在 `AskOut` 沒有這一項，ADR 也沒決定）
- 問答紀錄的網頁畫面。這次只存，用 SQL 查

## 6. 測試對象

| 行為 | 測試檔 | 種類 |
| --- | --- | --- |
| 問答紀錄存下且帶 user_id、不存段落 id | `tests/test_qa_log_db.py` | 資料庫，交易內復原 |
| 正解比對、hit@k、recall@k、MRR、路由準確率 | `tests/test_rag_metrics.py` | 純函式 |
| 出題抽樣避開雜訊與短段落、每個來源最多 1 段；原文核對不過的題目丟掉 | `tests/test_rag_questions.py` | 純函式＋假 AI |
| 你的題目檢查抓得到找不到的原文 | `tests/test_rag_check_mine_db.py` | 資料庫 |
| 標題含來源名稱 | `tests/test_search_text.py` | 純函式（已有的檔案加測試） |
| 標題改了會重算向量；內文和標題都沒變就沿用 | `tests/test_search_plan.py` | 純函式（已有的檔案） |
| 路由的 schema 沒有主題、有關鍵字 | `tests/test_ask_route.py` | 純函式 |
| 關鍵字搜尋找得到英文字；RRF 合併；門檻篩掉低分；空結果 | `tests/test_ask_retrieve_db.py` | 資料庫 |
| 前後段補齊、合併、排序 | `tests/test_ask_neighbors.py` | 純函式 |
| 大表格挑列 | `tests/test_ask_tables.py` | 純函式 |
| 引用原文核對、`found=False`、檢索為空時不呼叫 AI | `tests/test_ask_answer.py` | 假 AI（已有的檔案） |
| 篩選後搜尋只找篩到的來源、篩不到時退回；文件太長時改走搜尋 | `tests/test_ask_routes_db.py` | 資料庫＋假 AI |
| 別名產生、完全相等、撞名變候選 | `tests/test_ask_aliases.py` | 純函式 |
| 找獎學金用最像的段落、共用來源同分、沒段落的不出現 | `tests/test_find_chunks_db.py` | 資料庫 |

資料庫測試照現有慣例：自己建假的來源與段落，在交易裡跑完就復原，不依賴本機的真實資料（記取 11-19 CI 的教訓）。向量用固定的假向量，不呼叫嵌入 API。

## 7. 檢查表

每一行是一組紅綠。「→ verify」是要貼上輸出的指令（在 `backend/` 執行）。

### 段 0：開工前
- [ ] 切回 `main`，未提交的 `docs/adr.md`、`docs/rag-decisions.md`、本計畫照你的指示提交 -> verify: `git branch --show-current && git status --short`
- [ ] 完整檢查是綠的（基準） -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 1：問答紀錄
- [ ] 遷移：新增 `qa_logs`（讀過再套用） -> verify: `uv run alembic upgrade head && uv run alembic current`
- [ ] 問一題後存下一筆紀錄，帶 user_id、路線、段落位置與相似度、費用 -> verify: `uv run pytest tests/test_qa_log_db.py -q`
- [ ] 紀錄不存段落 id -> verify: `uv run pytest tests/test_qa_log_db.py -q`
- [ ] 寫紀錄失敗時照樣回傳答案 -> verify: `uv run pytest tests/test_qa_log_db.py -q`
- [ ] 段 1 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 2：評估工具與基準線
- [ ] 正解比對：同來源且原文在段落裡才算 -> verify: `uv run pytest tests/test_rag_metrics.py -q`
- [ ] hit@k、recall@k、MRR 的計算 -> verify: `uv run pytest tests/test_rag_metrics.py -q`
- [ ] 路由準確率與名稱對應準確率（含「不該對到」） -> verify: `uv run pytest tests/test_rag_metrics.py -q`
- [ ] 出題抽樣避開雜訊與短段落、每個來源最多 1 段、固定種子 -> verify: `uv run pytest tests/test_rag_questions.py -q`
- [ ] 原文核對不過的題目丟掉並計數 -> verify: `uv run pytest tests/test_rag_questions.py -q`
- [ ] 你的題目檢查列出找不到原文的題號 -> verify: `uv run pytest tests/test_rag_check_mine_db.py -q`
- [ ] 產生約 100 題（約 NT$2） -> verify: `uv run python -m app.features.search.evaluation.questions --count 100 --max-cost 5`
- [ ] 給你的題目範本 `backend/data/eval/rag/questions-mine.json`（3 個範例，說明每個欄位） -> verify: `uv run python -m app.features.search.evaluation.check_mine`
- [ ] 基準線報告 `docs/eval/<日期>-rag-baseline.md` -> verify: `uv run python -m app.features.search.evaluation.run --label baseline --max-cost 10`
- [ ] 段 2 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 3：索引改版
- [ ] 遷移：`chunks.embed_hash`（讀過再套用） -> verify: `uv run alembic upgrade head && uv run alembic current`
- [ ] 標題是「來源名稱 > 章節路徑」，沒有章節就只有來源名稱 -> verify: `uv run pytest tests/test_search_text.py -q`
- [ ] 標題改了就重算，標題與內文都沒變就沿用 -> verify: `uv run pytest tests/test_search_plan.py -q`
- [ ] 表格說明照內文沿用，不重新叫 AI -> verify: `uv run pytest tests/test_search_plan.py -q`
- [ ] 路由 schema 沒有主題（`route-3`） -> verify: `uv run pytest tests/test_ask_route.py -q`
- [ ] 建索引不再標主題、檢索不再篩主題 -> verify: `uv run pytest tests/test_ask_retrieve_db.py -q`
- [ ] 遷移：刪掉 `chunks.topics`（程式不再讀寫之後才套用） -> verify: `uv run alembic upgrade head && uv run alembic current`
- [ ] 全部重建（約 NT$11） -> verify: `uv run python -m app.features.search.index --max-cost 20`
- [ ] 重建後沒有缺向量的段落 -> verify: `docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select count(*) from chunks where embedding is null or embed_hash is null"'`
- [ ] 段 3 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 4：檢索改版
- [ ] 遷移：`chunks.search_vector` 與 GIN 索引（讀過再套用） -> verify: `uv run alembic upgrade head && uv run alembic current`
- [ ] 路由 schema 有英文關鍵字（`route-4`） -> verify: `uv run pytest tests/test_ask_route.py -q`
- [ ] 關鍵字搜尋找得到含那個英文字的段落 -> verify: `uv run pytest tests/test_ask_retrieve_db.py -q`
- [ ] 向量與關鍵字用 RRF 合併，取前 8 段 -> verify: `uv run pytest tests/test_ask_retrieve_db.py -q`
- [ ] 設了門檻時，向量名單去掉低於門檻的段落；沒設時不篩 -> verify: `uv run pytest tests/test_ask_retrieve_db.py -q`
- [ ] 兩份名單都空時回傳空清單 -> verify: `uv run pytest tests/test_ask_retrieve_db.py -q`
- [ ] 前後段補齊，只補同一份快照 -> verify: `uv run pytest tests/test_ask_neighbors.py -q`
- [ ] 相鄰的組合併、照命中名次排、組內照原文順序 -> verify: `uv run pytest tests/test_ask_neighbors.py -q`
- [ ] 大表格只留表頭與含關鍵字的列；小表格不動 -> verify: `uv run pytest tests/test_ask_tables.py -q`
- [ ] 一列都沒對到時留表頭與前面的列到 3,000 字 -> verify: `uv run pytest tests/test_ask_tables.py -q`
- [ ] 交給 AI 的段落標出來源名稱 -> verify: `uv run pytest tests/test_ask_answer.py -q`
- [ ] 段 4 檢索數字（只跑檢索層） -> verify: `uv run python -m app.features.search.evaluation.run --label retrieval-4 --only retrieval --max-cost 3`
- [ ] 段 4 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 5：回答改版
- [ ] 原文在那段資料裡就標核對通過 -> verify: `uv run pytest tests/test_ask_answer.py -q`
- [ ] 原文不在就標待確認，編號不存在照樣列為無效 -> verify: `uv run pytest tests/test_ask_answer.py -q`
- [ ] `found=False` 時沒有出處 -> verify: `uv run pytest tests/test_ask_answer.py -q`
- [ ] 檢索為空時不呼叫 AI、直接 `found=False` -> verify: `uv run pytest tests/test_ask_answer.py -q`
- [ ] API 回傳 `found`、`quote`、`verified`，重新產生前端型別 -> verify: `cd ../frontend && npm run gen:api && npm run build`
- [ ] 網頁顯示原文、`[C3 待確認]`、找不到的訊息（用假的回應檢查，不送出真的問題） -> verify: 瀏覽器檢查截圖（只截問答頁，不截個人資料）
- [ ] 段 5 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app && cd ../frontend && npm run build`

### 段 6：新路線與文件上限
- [ ] 路由可以分出 `filter_search`（`route-5`） -> verify: `uv run pytest tests/test_ask_route.py -q`
- [ ] 篩選後搜尋只在篩到的來源裡找 -> verify: `uv run pytest tests/test_ask_routes_db.py -q`
- [ ] 篩不到時退回 semantic 並寫說明 -> verify: `uv run pytest tests/test_ask_routes_db.py -q`
- [ ] 文件超過上限時改在這份文件裡搜尋並寫說明 -> verify: `uv run pytest tests/test_ask_routes_db.py -q`
- [ ] 網頁有新路線的名稱 -> verify: `cd ../frontend && npm run gen:api && npm run build`
- [ ] 段 6 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app && cd ../frontend && npm run build`

### 段 7：名稱對應加別名
- [ ] 從名稱產生括號裡的字、全大寫縮寫、中文名稱 -> verify: `uv run pytest tests/test_ask_aliases.py -q`
- [ ] 別名完全相等且只有一筆就採用 -> verify: `uv run pytest tests/test_ask_aliases.py -q`
- [ ] 別名撞名時不採用，列成候選 -> verify: `uv run pytest tests/test_ask_aliases.py -q`
- [ ] 現有資料裡撞名的別名數量（寫進報告） -> verify: `uv run python -m app.features.search.aliases --report`
- [ ] 段 7 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 8：一句話找獎學金改用段落
- [ ] 每筆獎學金的分數是它來源裡最像的那段 -> verify: `uv run pytest tests/test_find_chunks_db.py -q`
- [ ] 共用來源的幾筆同分、照 id 排 -> verify: `uv run pytest tests/test_find_chunks_db.py -q`
- [ ] 沒有段落的獎學金不出現在語意結果 -> verify: `uv run pytest tests/test_find_chunks_db.py -q`
- [ ] 搜尋框的混合搜尋照常運作（既有測試） -> verify: `uv run pytest tests/test_search_fusion.py tests/test_list_archived_db.py -q`
- [ ] 段 8 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 9：校準與改版後評估
- [ ] 改版後評估報告，並列改之前與改之後 -> verify: `uv run python -m app.features.search.evaluation.run --label after --compare baseline --max-cost 10`
- [ ] R3 門檻：從分布算出數字，寫進 `SIMILARITY_FLOOR` -> verify: `uv run python -m app.features.search.evaluation.run --label floor --only retrieval --max-cost 3`
- [ ] 設門檻後 hit@8 掉不超過 2 個百分點 -> verify: 對照上一行與 `after` 報告的 hit@8
- [ ] 名稱門檻：0.60–0.90 每格的對錯數，取錯最少的 -> verify: `uv run python -m app.features.search.evaluation.run --label match --only routing --max-cost 3`
- [ ] 人工抽查 10 題的評審結果（你打勾） -> verify: `uv run python -m app.features.search.evaluation.run --tally <日期>-after`
- [ ] C2、R2、R4、R6 的數字整理成決策說明給你 -> verify: 文件 `docs/rag-decisions-2.md`
- [ ] 段 9 完整檢查 -> verify: `uv run pytest && uv run ruff check . && uv run mypy app`

### 段 10：收尾
- [ ] 前端建置 -> verify: `cd ../frontend && npm run build`
- [ ] `docs/progress.md` 與學習卡 -> verify: `git diff --stat -- ../docs/progress.md ../docs/learning/day-13-rag.md`
- [ ] 知識圖更新 -> verify: `cd .. && graphify update .`
- [ ] 推上 main 後 CI 是綠的 -> verify: `gh run list --branch main --limit 1`

## 8. 費用

| 項目 | 約多少 |
| --- | --- |
| AI 出 100 題 | NT$2 |
| 段落向量全部重算（段 3） | NT$11 |
| 評估：基準線、段 4、改版後、門檻，共 4–5 次 | NT$15 |
| 開發時試問幾題 | NT$2 |
| **合計** | **約 NT$30**（每月上限 NT$7,000） |

改完以後每題問答的費用：前後段約多 NT$0.03、引用原文約多 NT$0.01；檢索為空時少一次 AI 呼叫。

## 9. 你要做的事

1. 核准這份計畫（現在）
2. 決定 `docs/adr.md`、`docs/rag-decisions.md` 和這份計畫什麼時候提交到 main（段 0）
3. 寫約 20 題：段 2 做出範本後開始，約 1.5–2.5 小時；能在段 3 前寫好最好
4. 段 9 抽查 10 題的評審結果，約 20 分鐘
5. 段 9 之後決定 C2、R2、R4、R6

## 10. Claude 自行決定（小問題，請事後檢查）

1. 評估程式放在 `features/search/evaluation/`，不放在現有的 `features/evaluation/`，避免多一條跨功能 import
2. 正解存「來源＋原文」，比對時用 `quote_in_source`；問答紀錄存段落位置（來源、快照、position），不存段落 id
3. 問答紀錄只在 API 寫，終端機指令與評估不寫
4. 出題時每個來源最多抽 1 段，固定亂數種子；雜訊標題的清單寫在程式裡
5. 生成層用你的 20 題＋AI 題目抽 10 題，共 30 題（ADR-121 估的量）
6. 評審打 1–5 分，忠實度與正確度分開打
7. `chunks.topics` 刪掉，`topics-1` 提示詞檔一起刪（git 歷史還在）
8. 段落標題格式「來源名稱 > 章節路徑」，沒有章節就只有來源名稱
9. 門檻只篩向量那份名單，不篩關鍵字那份：關鍵字搜尋本來就是補救向量找不到的情況。兩份都空才算找不到
10. 關鍵字搜尋與向量各取 30 段再合併，最後取 8 段（`TOP_CHUNKS` 不變，R2 等數字）
11. 前後段的排列：照命中名次分組，組內照原文順序，相鄰的組合併
12. 大表格挑列：表頭＋含關鍵字的列；一列都沒對到就留前面的列到 3,000 字
13. 交給 AI 的每一段前面寫來源名稱
14. 核對不過的引用用 `[C3 待確認]` 標在答案裡，出處下面寫一句說明
15. `DOCUMENT_MAX_CHARS` = 60,000 字（約 1.5 萬 tokens，一題約 NT$0.15）
16. 別名只用「完全相等」比對，不用「包含」，避免短縮寫誤中
17. R3 門檻：正解漏掉 ≤ 5% 的最高值；名稱門檻：錯誤最少的格子
18. 新路線的網頁名稱「依條件篩選後搜尋原文」
19. 學習卡放 `docs/learning/day-13-rag.md`，每段一張

## 11. 架構審查（和先前決定的關係）

- **ADR-051 的四條路線變五條**：ADR-132 已記錄這個修改。
- **ADR-036 C 被 ADR-126 取代**：段 3 刪掉主題欄位之後，就不能直接回頭；要回頭得重新標主題，約 NT$5。
- **架構文件 PR（`feat/architecture-docs`）**
  - 這次的程式都在 search 功能裡，沒有新的跨功能 import。
  - 那個 PR 合併後，import 規則照樣會過。
  - 如果實作時發現非加不可，會先停下來問你。
- **個人資料**：問答紀錄的問題文字可能含國籍、科系，只存在本機資料庫與備份，不上傳（ADR-012、013）。問題本來就會送給 Gemini 做路由，這點和現在一樣。
