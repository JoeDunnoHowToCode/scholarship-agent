# 斷路器事件的兩個漏洞：實作計畫（2026-11-28）

狀態：**草稿，等你核准**。核准前不改程式。

- 事件：11-25 來源 #10467（Imperial 的獎學金總表）一次抽取花了 NT$6.7，超過每個來源 NT$5 的上限，斷路器打開；斷路器沒人重設，AI 停了 3 天（11-28 手動重設）
- 你的選擇（11-28）：漏洞一選 B、漏洞二選 B → ADR-140、ADR-141

## 0. 一句話

讓抽取的 AI 認得「很多種獎學金的總表頁」，核對過就停用、候選直接排除；斷路器開著時每日報告寫出來，害它跳開的來源已經停用時，下一輪開始前自動關回。

## 1. 設計草圖

### 漏洞一：AI 標記總表頁（ADR-140）

**資料**（不加資料表欄位，存在 `scholarships.extracted` 裡，和 `not_scholarship` 一樣）

- `Outline` 與 `ScholarshipDraft` 加兩個欄位：
  - `listing_page: bool = False`：這一頁主要是列出很多種**不同**獎學金的總表，每種只有名稱、一兩句說明或連結，細節在各自的網頁
  - `listing_page_evidence: str | None`：逐字引用能看出是總表的原文（例如標題、「Search our scholarships」、列出的獎學金名稱）
- 不算總表：一頁詳細寫了同一個提供者的幾種獎學金（ADR-108 會拆成多筆）、一個獎學金分很多國家或梯次
- `merge.py`：照 `not_scholarship` 的做法，把 outline 的值帶進初稿

**提示詞**：`outline-13`、`extract-20`（加上面的定義）。照 ADR-104，改版不會讓已抽過的來源重抽；之後原文有變、或新的候選，才用新版

**核對**：`listing_page` 是 true 時加一條核對（`verify.py` 的 `found["listing_page"]`），核對的 AI 看引用和原文判斷「這一頁是列出多種不同獎學金的總表，各獎學金的細節在別的網頁」

**核對通過（supported）之後**

| 來源 | 處理 |
| --- | --- |
| 候選 | 排除（rejected），原因「這一頁是很多種獎學金的總表，不是單一獎學金」，進每週摘要 |
| 已加入 | 停用來源、封存獎學金，`review_note` 寫「判斷是獎學金總表：「引用」」；每日報告列出來；判斷錯在設定頁重新打開（和 `not_scholarship` 同一套） |

- 判斷改了（之後重抽不再是總表）：自己打開，和 `not_scholarship` 一樣（使用者在設定頁停用的不動）
- 核對沒通過：只記在 `verification`，照常存檔（見「Claude 自行決定」第 1 點）

### 漏洞二：每日報告寫出斷路器＋自動關回（ADR-141）

**資料**：`breakers` 加一欄 `source_id`（可以空白，外鍵到 `sources`，來源刪掉時設成空白）。**先手寫遷移、套用，再改程式**（11-19 的教訓：worker 用磁碟上的程式開工作）

- `open_breaker(session, reason, source_id=None)`：只有「單一來源花太多」（`jobs.py` 的 `CostLimitError`）傳 `source_id`；每月上限、金鑰、額度問題不傳

**自動關回**：`auto_reset(session) -> str | None`，在 `tick()` 決定「今天開始新的一輪」時、把來源排進佇列之前呼叫

- 條件全部成立才關回：
  1. 斷路器開著
  2. 有 `source_id`（是單一來源花太多造成的）
  3. 那個來源已經不在每日檢查裡（停用、排除，或已刪除）
- 關回時寫一則系統通知：「斷路器自動恢復：害它跳開的來源 X 已停用」
- 其他情況維持開著，等你手動重設（ADR-056 的設計不變）

**每日報告**：斷路器開著時，報告加一行

```text
斷路器從 11-25 開著，AI 暫停：186 個來源只抓不抽、評分跳過。原因：來源 10467 花了 NT$6.7，超過 NT$5.0；處理好後執行 uv run python -m app.features.pipeline.breaker --reset
```

- 「只抓不抽」的個數＝這輪結果是 `fetch_only` 的來源數

### 邊界情況

- 自動關回後又有別的來源超過 NT$5：照常再打開，有每月上限 NT$7,000 擋著
- 害它跳開的來源還在每日檢查裡（例如只是那天特別貴）：不自動關回，報告每天提醒
- 同時有兩個原因（先單一來源、後來每月上限）：`open_breaker` 只留第一次的原因（現有行為）。每月上限的時候，`jobs.py` 收尾那一段會再次打開，所以就算自動關回，也會馬上被每月上限再打開

## 2. 不在範圍內

- 發現是總表後，提早停下、不抽各段落（可以再省錢）：核對在抽完之後才做，要改流程順序，先不做
- 總表上的獎學金逐一加成候選：agent 的另一個功能，之後再說
- 核對沒通過的總表判斷列進設定頁的「待你確認」（ADR-115）：先看實際會出現幾個
- 已加入的來源用新提示詞重抽：照 ADR-104 不自動重抽

## 3. 測試對象

| 行為 | 測試檔 |
| --- | --- |
| 標記總表時，核對清單多一條 `listing_page` | `tests/test_verify.py` |
| outline 的總表判斷帶進初稿 | `tests/test_merge.py` |
| 已加入的來源核對通過：停用、封存、寫原因 | `tests/test_not_scholarship_db.py` |
| 候選核對通過：排除，原因是總表 | `tests/test_not_scholarship_db.py` |
| 每日報告列出判斷是總表而停用的來源 | `tests/test_pipeline_messages.py` |
| 斷路器記下是哪個來源造成的 | `tests/test_breaker_db.py`（新） |
| 那個來源停用了：自動關回並通知 | `tests/test_breaker_db.py` |
| 那個來源還在檢查／沒有來源：維持開著 | `tests/test_breaker_db.py` |
| 斷路器開著時，報告寫出那一行 | `tests/test_pipeline_messages.py` |

## 4. 檢查表

- [x] ADR-140、141 寫進 `docs/adr.md` -> verify: `grep -n "ADR-14[01] " docs/adr.md`（11-28；另一個 session 的 ADR-121–139 還沒 commit，所以編號接在 139 後面）
  ```
  687:### ADR-140 抽取的 AI 標記「很多種獎學金的總表頁」，核對過就停用…
  692:### ADR-141 斷路器開著時每日報告寫出來；單一來源花太多而那個來源已停用時自動關回…
  ```
- [ ] 遷移 `breakers.source_id`（先手寫、讀過、套用，再改程式） -> verify: `uv run alembic upgrade head`，SQL 貼上欄位存在
- [ ] 斷路器記下是哪個來源造成的 -> verify: `uv run pytest tests/test_breaker_db.py -k records`
- [ ] 那個來源停用了：下一輪開始前自動關回並通知 -> verify: `uv run pytest tests/test_breaker_db.py -k resets`
- [ ] 那個來源還在檢查、或不是單一來源造成的：維持開著 -> verify: `uv run pytest tests/test_breaker_db.py -k stays`
- [ ] 斷路器開著時，每日報告寫出那一行 -> verify: `uv run pytest tests/test_pipeline_messages.py -k breaker`
- [ ] 標記總表時，核對清單多一條 -> verify: `uv run pytest tests/test_verify.py -k listing`
- [ ] outline 的總表判斷帶進初稿 -> verify: `uv run pytest tests/test_merge.py -k listing`
- [ ] 提示詞 `outline-13`、`extract-20` -> verify: `uv run pytest tests/test_schemas.py`，貼上版本號
- [ ] 已加入的來源核對通過：停用、封存、寫原因 -> verify: `uv run pytest tests/test_not_scholarship_db.py -k listing_disables`
- [ ] 候選核對通過：排除 -> verify: `uv run pytest tests/test_not_scholarship_db.py -k listing_rejects`
- [ ] 每日報告列出判斷是總表而停用的來源 -> verify: `uv run pytest tests/test_pipeline_messages.py -k listing`
- [ ] 實跑：#10467 的快照只跑 outline＋核對，貼上 `listing_page` 與核對結果（應該是 true、supported）；再跑一個一頁拆成多筆的正常來源（應該是 false），約 NT$1 -> verify: 一次性腳本的輸出
- [ ] 完整檢查並推上 main -> verify: `set -o pipefail; uv run pytest && uv run ruff check . && uv run mypy app`
- [ ] 推上後看 CI -> verify: `gh run list --limit 1`
- [ ] 學習卡、`docs/progress.md` -> verify: 檔案已更新

## 5. 費用

- 實跑檢查約 NT$1
- 之後每次抽取多一個欄位，輸出多幾十個 tokens，可以忽略
- 不重抽現有來源

## 6. Claude 自行決定（小問題，請事後檢查）

1. 總表判斷核對沒通過時只記下來、照常存檔，不停用也不列進「待你確認」：判斷錯會停掉真的獎學金，寧可漏擋；漏掉的還有「連續 3 次抽不到就停用」和每個來源 NT$5 的上限
2. 自動關回放在「新的一輪開始前」，不是每 15 分鐘檢查一次：一天最多一次，關回後就從新的一輪開始，比較好追
3. 停用的判斷用「不在每日檢查裡」（`status` 不是 approved 或 `enabled` 是 false），和總檢查 A6 用同一個條件
4. 報告那一行寫原因與重設指令，你不用另外查
