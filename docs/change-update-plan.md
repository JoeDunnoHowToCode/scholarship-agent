# 只更新變了的欄位＋更新鈴鐺 計畫（2026-12-06）

狀態：**動工中**（12-06 選 1B、2C、3B；12-08 說「開始段 1」）。段 1 的 issue：#11–#14。軌道：一般功能（Gate 1–3）。

## 問題

用例子講：某個學程的網頁，輪播的字從 `Partners` 換成 `Students`。現在的系統會：

1. 判斷「網頁有變」。
2. 把這個來源的所有頁面（平均 3.7 頁、約 1 萬 tokens）整份重讀，約 11 次 AI 呼叫、NT$1.09。
3. AI 每次寫法不同，所以截止日、金額這些沒變的欄位也可能被換掉。

查到的數字（11/23–12/5，`llm_calls` 與快照）：

| 項目 | 數字 |
| --- | --- |
| 平常一天重讀的來源 | 約 30 個，NT$35 |
| 每月（平常日） | 約 NT$1,050 |
| 182 次重讀裡，網頁文字完全沒變的 | 25 次（14%） |
| 182 次重讀裡，變的行沒有日期、金額、數字的 | 25 次（14%） |
| 變動的字數 | 中位數 509 字；150 次在 2,000 字以內 |
| 重讀後記到「有變更」的 | 191 次裡 182 次 |
| 每 30 天強制重讀的費用上限 | 約 NT$310／月 |

你的目標（12-04 到 12-06 的討論）：

- 花越少越好，目標每月 NT$100。
- 資料正確最重要；資料確認沒問題後就不要再被動到。
- 官網真的改了，系統自動更新那個欄位。
- 每筆獎學金有一個鈴鐺：資料更新過、你還沒看，就亮紅色。
- 保留：核對沒過再抽一次（ADR-111）、獎學金說明、同頁其他獎學金（ADR-108）。

## 設計

### 名詞

- **變動的行**：新版網頁有、舊版沒有的行，加上舊版有、新版沒有的行。空白和換行位置不同不算。
- **守門**：把變動的行交給 AI，只問「這影響哪一筆獎學金的哪一類欄位」。它不抽資料。
- **欄位組**：一起換的一組欄位。例如「申請期」這組包含申請窗口、是否開放、申請方式。
- **欄位合併**：重讀之後，只把受影響的欄位組換成新的，其他欄位留舊的。

### 流程（每個來源，網頁雜湊變了之後）

```text
抓到新版網頁
  └─ 程式：算出變動的行
        ├─ 沒有變動的行 → 不呼叫 AI，只記下新快照（結果：unchanged）
        ├─ 變動太大（超過 4,000 字，或多了新的頁面，或還沒抽過）→ 照現在的方式整份重讀
        └─ 其他 → 守門（AI，一次呼叫，只送變動的行＋現有獎學金的名稱與欄位值）
              ├─ 回答「無關」→ 只記下新快照（結果：noise）
              ├─ 回答「結構變了」（多了或少了獎學金、整頁改寫）→ 整份重讀
              └─ 回答「第 N 筆的某幾個欄位組」→ 只重讀那一筆，做欄位合併
程式另外檢查：每個沒被換的欄位，它存著的原句在新版網頁還找得到嗎？
  └─ 找不到 → 那個欄位組也算受影響，一起重讀
```

### 分三段做，每段做完都量一次

| 段 | 做什麼 | 用 AI 嗎 | 預估效果 |
| --- | --- | --- | --- |
| 1 | 程式算「變動的行」；沒有變動就不重讀 | 不用 | 少 37% 的重讀（12-08 重跑 10 天：314 次可比的重抽擋下 115 次；原本估 14%） |
| 2 | 守門：無關的變動不重讀 | 每次約 NT$0.01–0.02 | 上線後看紀錄才知道 |
| 3 | 欄位合併：只重讀受影響的那一筆、只換受影響的欄位組 | 重讀一筆約 NT$0.3–0.5（估） | 資料不再被洗；鈴鐺才有意義 |
| 4 | 鈴鐺 | 不用 | — |

### 資料模型

- 不改 `scholarships`、`changes` 的結構。
- `extracted["meta"]["snapshots"]`：每次（不論有沒有重讀）都更新成新快照的雜湊，和現在 `noise` 的做法一樣。
- 欄位合併後，`extracted` 整個重新指定（JSONB 規定），並在同一個交易裡寫 `changes`。
- 鈴鐺要記「你上次看這筆的時間」：`scholarships.changes_seen_at`（1B，需要遷移）。目前只有一個使用者，所以放在獎學金上；之後多人使用要搬到每人一筆的表。
- `sources.gate_log`（JSONB，需要遷移）：守門最近 30 次的回答，給上線後檢查用。

### 介面（新的函式）

| 函式 | 放哪 | 做什麼 |
| --- | --- | --- |
| `changed_lines(old_text, new_text) -> Lines` | `scholarships/textdiff.py`（新） | 純函式：回傳多的行、少的行 |
| `gate(llm, lines, rows) -> GateResult` | `scholarships/gate.py`（新） | 一次 AI 呼叫，提示詞 `gate-1` |
| `quotes_lost(extracted, new_text) -> set[str]` | `scholarships/gate.py` | 純函式：原句不見的欄位組 |
| `merge_groups(old, new, groups) -> dict` | `scholarships/merge.py`（已有） | 純函式：只換指定的欄位組，連同它們的核對結果 |
| `extract_source(...)` | `scholarships/extract.py`（已有） | 改成上面的流程 |

欄位組（第一版）：

| 欄位組 | 包含的欄位 |
| --- | --- |
| `deadline` | `windows`、`offered`、`how_to_apply`、沒有日期的原因、`deadline` |
| `amount` | `amounts`、`amount`、`coverage` |
| `eligibility` | 國籍相關、`degrees`、`language_requirements`、`other_eligibility` |
| `documents` | `requirements` |
| `categories` | `categories`（名額與地區類別） |

`GateResult`：`{"verdict": "unrelated" | "structure" | "fields", "edits": [{"scholarship": 名稱, "groups": [...], "evidence": 變動的行裡的一句}]}`。`evidence` 由程式確認真的在變動的行裡，不在就當成「結構變了」，整份重讀（保守）。

### 鈴鐺

- 亮的條件：這筆獎學金有 `changes.changed_at` 比「你上次看的時間」新的紀錄。
- 列表卡片和詳細頁都顯示；打開詳細頁就算看過，鈴鐺熄掉。
- 詳細頁原本就有變更紀錄（`ScholarshipDetail.changes`），沿用；沒看過的那幾筆標出來。
- API：`ScholarshipOut` 加 `has_unseen_changes: bool`。

### 邊界情況

| 情況 | 結果 |
| --- | --- |
| 變動的行全是 email 代碼、UUID、時間戳 | 先用 `relevance.PER_LOAD` 拿掉，剩下沒有就算沒變 |
| 守門呼叫失敗（`LLMError`） | 這個來源今天不更新，快照不前進，明天再試 |
| 守門指到不存在的獎學金名稱 | 當成「結構變了」，整份重讀 |
| 只重讀一筆，但核對沒過 | 照 ADR-111 再抽一次；還是比舊的差，就留舊的欄位並標記待確認 |
| 受影響的那筆是「同頁其他獎學金」 | 用現有的 `focus` 重讀那一筆 |
| PDF 來源 | 第一版不做欄位合併，照舊整份重讀（PDF 來源很少） |
| 提示詞改版後想全部重讀 | 照舊用 `force`（ADR-104） |
| 斷路器打開、超過每月上限 | 照舊，守門也受上限管（走 `gemini()`） |

### 範圍外

- 不改抽取的提示詞（`extract-19` 等），不全部重抽。
- 不處理「第一次抽的資料對不對」：那四分之一核對沒過的資料另外處理。
- 不處理找新大學的 agent、挑子頁的固定花費（每天約 NT$3.4，每月約 NT$100）。
- 不做 Batch API、免費額度、context caching。
- 網頁欄位用深淺區分（你 12-05 提的）另外做。

### 費用預估（誠實版）

- 這個計畫做完，抽取這部分估每月 **NT$20–170**。差距看「整份重讀」和「只重讀一筆」各佔幾成，上線後才準。
- 加上範圍外的固定花費約 NT$100，總額估 **NT$120–270**。
- 所以單靠這個計畫**到不了 NT$100**。要到 NT$100 還得處理範圍外的項目，另外決定。

## 上線後檢查守門（取代試跑；你 12-06 選 3B 不試跑）

- 守門每次的回答（無關、結構變了、哪些欄位）和當時變動的行，記在 `sources.gate_log`（JSONB，只留最近 30 筆）。
- 上線後前 3 天，我人工看所有回答「無關」的紀錄，算漏報（官網真的改了卻說無關）。這不用再呼叫 AI，不多花錢。
- 停止規則：漏報超過 40 次裡的 1 次，就先把守門關掉（回到段 1 的做法），回來跟你討論。

架構審查（你選 2C＋3B 的後果）：安全網拿掉、守門又沒先量過，上線頭幾天如果守門漏報，沒有別的機制會發現。補救靠兩件事：程式檢查「存著的原句還在不在」，以及上面的人工檢查。

## 要測的行為

| 行為 | 測試檔 |
| --- | --- |
| 只有換行或順序不同，沒有變動的行 | `tests/test_textdiff.py` |
| 每次載入都換的 email 代碼不算變動 | `tests/test_textdiff.py` |
| 沒有變動的行時，不呼叫 AI、結果是 unchanged | `tests/test_patch_db.py` |
| 守門說無關：不重讀，快照前進，沒有變更紀錄 | `tests/test_patch_db.py` |
| 守門的 evidence 不在變動的行裡：整份重讀 | `tests/test_gate.py` |
| 守門指到不存在的獎學金：整份重讀 | `tests/test_gate.py` |
| 欄位合併只換指定的欄位組，其他欄位和核對結果不動 | `tests/test_merge_groups.py` |
| 沒被換的欄位，原句不見了，也會被重讀 | `tests/test_gate.py` |
| 只改截止日時，變更紀錄只有 `windows` 一筆，和覆寫在同一個交易 | `tests/test_patch_db.py` |
| 重讀比舊的差時，留舊的欄位 | `tests/test_patch_db.py` |
| 有新的變更紀錄時 `has_unseen_changes` 是 true，看過後是 false | `tests/test_bell_db.py` |
| 重複執行同一個來源，結果相同（RQ 冪等） | `tests/test_patch_db.py` |

## 清單

每一項做完，把指令的輸出貼在下面才打勾。

### 段 1：沒有變動就不重讀

- [x] 換行或順序不同不算變動 -> verify: `cd backend && uv run pytest tests/test_textdiff.py -k reflow`

  ```
  4 passed, 2 deselected in 0.26s
  ```

- [x] email 代碼、UUID、時間戳不算變動 -> verify: `cd backend && uv run pytest tests/test_textdiff.py -k per_load`

  ```
  2 passed, 4 deselected in 0.23s
  ```

- [x] 沒有變動的行時不呼叫 AI -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k no_real_change`

  ```
  1 passed in 2.97s
  ```

- [x] 用舊資料重跑，確認會擋下那 25 次 -> verify: `cd backend && PYTHONPATH=. uv run python -m app.features.scholarships.replay --rule lines`

  ```
  （worktree 裡沒有快照，加了 --days 10 --snapshot-dir 指到主資料夾的快照）
  最近 10 天的重抽：364 次
    文字有變：照舊重抽：199
    文字沒變：新規則會擋下：115
    第一次抽（沒有舊版可比）：50
  抽查：擋下的 115 次，新舊兩版的字（不計順序）全部完全一樣；字數不同卻被擋下的 0 次
  ```


### 段 2：守門

- [ ] 守門說無關：不重讀、快照前進、沒有變更紀錄 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k unrelated`
- [ ] evidence 不在變動的行裡：整份重讀 -> verify: `cd backend && uv run pytest tests/test_gate.py -k evidence`
- [ ] 指到不存在的獎學金：整份重讀 -> verify: `cd backend && uv run pytest tests/test_gate.py -k unknown_name`
- [ ] 守門呼叫失敗：快照不前進 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k gate_fails`
- [ ] 守門的費用記在 `llm_calls`，feature 是 `gate` -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k cost_recorded`
- [ ] 守門的回答與變動的行記在 `sources.gate_log`，只留最近 30 筆（先遷移、再改模型） -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k gate_log`
- [ ] 上線後前 3 天人工檢查「無關」的紀錄，貼出漏報數 -> verify: `cd backend && uv run python -m app.features.scholarships.replay --gate-log`

### 段 3：欄位合併

- [ ] 只換指定的欄位組，其他不動 -> verify: `cd backend && uv run pytest tests/test_merge_groups.py`
- [ ] 沒被換的欄位原句不見了，也重讀 -> verify: `cd backend && uv run pytest tests/test_gate.py -k quotes_lost`
- [ ] 只改截止日：變更紀錄只有一筆，同一個交易 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k deadline_only`
- [ ] 重讀比舊的差：留舊的 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k keeps_old`
- [ ] 同頁其他獎學金也能只重讀那一筆 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k other_scholarship`
- [ ] 重複執行結果相同 -> verify: `cd backend && uv run pytest tests/test_patch_db.py -k idempotent`
- [ ] 拿掉 30 天強制重讀（2C） -> verify: `cd backend && uv run pytest tests/test_relevance.py tests/test_patch_db.py -k no_forced`

### 段 4：鈴鐺

- [ ] 遷移：`scholarships.changes_seen_at`（1B；先寫遷移、讀過、套用，再改模型） -> verify: `cd backend && uv run alembic upgrade head && uv run alembic current`
- [ ] 有新的變更紀錄時 `has_unseen_changes` 是 true -> verify: `cd backend && uv run pytest tests/test_bell_db.py -k unseen`
- [ ] 看過之後是 false -> verify: `cd backend && uv run pytest tests/test_bell_db.py -k seen`
- [ ] 前端型別重新產生、建置通過 -> verify: `cd frontend && npm run gen:api && npm run build`
- [ ] 列表與詳細頁的鈴鐺截圖（用假資料，不按儲存） -> verify: 截圖放 `.screenshots/bell/`

### 收尾

- [ ] 完整檢查 -> verify: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`
- [ ] 跑完一天的每日檢查後，對照當天花費 -> verify: `cd backend && uv run python -m app.features.costs`
- [ ] 更新 `docs/progress.md`、寫學習卡 `docs/learning/day-NN.md`
- [ ] 你選的決定追加成 ADR（`docs/adr.md`）

## 你的決定（2026-12-06）

你選 **1B、2C、3B**。動工後追加成 ADR。

### 第 1 題：「你上次看這筆的時間」存在哪裡

| | 做法 | 代價 |
| --- | --- | --- |
| A | 存在瀏覽器（localStorage），不改資料庫 | 換瀏覽器或清資料後，鈴鐺會全部重來；後端不知道你看過沒 |
| B | 資料庫加一個欄位（需要遷移） | 多一次資料庫結構變更；之後多人使用也能用 |

### 第 2 題：每 30 天強制整份重讀（ADR-079 的安全網）

| | 做法 | 每月最多 | 代價 |
| --- | --- | --- | --- |
| A | 維持 30 天 | NT$310 | 光這條就超過預算；每月把資料洗一次，鈴鐺也會亮 |
| B | 改成 90 天 | NT$103 | 守門漏掉的變更，最晚 3 個月才發現 |
| C | 拿掉，靠「原句還在不在」的檢查 | NT$0 | 官網新增一段內容、而舊句子都還在時，要靠守門發現 |

### 第 3 題：試跑要花約 NT$3（上限 NT$5）

| | 做法 | 代價 |
| --- | --- | --- |
| A | 試跑 | 約 NT$3 |
| B | 不試跑，直接做 | 上線後才知道守門準不準 |

## Claude 自行決定

1. 計畫檔放 `docs/change-update-plan.md`，照 `docs/summary-plan.md` 的命名。
2. 「變動太大」的門檻先用 4,000 字（182 次裡 150 次在 2,000 字以內），上線後看紀錄再調。
3. 守門的 evidence 驗不過時一律整份重讀，寧可多花不要漏。
4. PDF 來源第一版不做欄位合併。
5. 獎學金說明：只有它引用的原句不見了才重做，不跟著每次更新重做。
6. 舊資料重跑的腳本做成可重複執行的指令（`scholarships.replay`），不留一次性腳本。
7. 不試跑之後，改成把守門的回答記下來、上線後人工檢查（不多花 AI 的錢）。這多一個 `sources.gate_log` 欄位，和 1B 的欄位放在同一次遷移。
8. 「搬家」只算 5 個字以上的段落（`textdiff.MIN_MOVED_WORDS`）。重跑舊資料時發現：兩個類別的截止日互換，被刪和被加的只是「12」「26」，會被當成搬家抵銷；加了測試 `test_reflow_swapped_values_are_a_change`，先紅後綠。
9. 比對以「字」為單位，不以「行」：網站換版型時同一句話常被拆成兩行。
10. `replay` 指令沒有自動測試：它是只讀的量測工具，判斷邏輯都在 `textdiff.changed_lines`，那裡有測試。它是先寫程式才跑的，不是 TDD。
11. 段 1 的結果名稱用現有的 `unchanged`（不新增結果代碼），每日報告的「沒變」會因此變多。
