# 斷路器事件的兩個漏洞：實作計畫（2026-11-28）

狀態：**你 11-29 核准；程式完成（11-29）**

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
  3. 那個來源已經不在每日檢查裡（停用或排除）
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
- [x] 遷移 `breakers.source_id`（先手寫、讀過、套用，再改程式） -> verify: `uv run alembic upgrade head`，SQL 貼上欄位存在（3a7a0b5）
  ```
  Running upgrade c3a9d58e2f41 -> d4f1a7c2b8e3, breakers source_id
   source_id | bigint |
      "breakers_source_id_fkey" FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE SET NULL
  uv run alembic check → No new upgrade operations detected.
  ```
- [x] 斷路器記下是哪個來源造成的 -> verify: `uv run pytest tests/test_breaker_db.py -k records`（red 88f0cb3、green bef5a50）
  ```
  1 passed, 3 deselected in 0.44s
  ```
- [x] 那個來源停用了：下一輪開始前自動關回並通知 -> verify: `uv run pytest tests/test_breaker_db.py -k resets`（red 7225064、green c7350a3）
  ```
  1 passed, 3 deselected in 0.44s
  ```
- [x] 那個來源還在檢查、或不是單一來源造成的：維持開著 -> verify: `uv run pytest tests/test_breaker_db.py -k stays`（5ded3df）。判斷寫在上一個 green 裡，所以測試一寫就通過；暫時拿掉判斷後兩個都失敗（`2 failed, 2 passed`），確認測試有在檢查
  ```
  2 passed, 2 deselected in 0.46s
  ```
- [x] 斷路器開著時，每日報告寫出那一行 -> verify: `uv run pytest tests/test_pipeline_messages.py -k breaker`（red dd4e923、green 727c3af）
- [x] 標記總表時，核對清單多一條 -> verify: `uv run pytest tests/test_verify.py -k listing`（red 8543d46、green d81d521）
  ```
  1 passed, 9 deselected in 0.02s
  ```
- [x] outline 的總表判斷帶進初稿 -> verify: `uv run pytest tests/test_merge.py -k listing`（red 2d05d70、green a68da1b）
  ```
  1 passed, 22 deselected in 0.03s
  ```
- [x] 提示詞 `outline-13`、`extract-20` -> verify: `uv run pytest tests/test_schemas.py`，貼上版本號（3640cd0）
  ```
  PROMPT_VERSION = "extract-20"  # 11-29：認得很多種獎學金的總表頁（ADR-140）
  OUTLINE_VERSION = "outline-13"  # 11-29：總表頁（ADR-140）
  3 passed in 0.02s
  ```
- [x] 已加入的來源核對通過：停用、封存、寫原因 -> verify: `uv run pytest tests/test_not_scholarship_db.py -k listing_page_disables`（red 8be8891、green 722d1a4）
- [x] 候選核對通過：排除 -> verify: `uv run pytest tests/test_not_scholarship_db.py -k candidate_is_rejected`（red e712b21、green 40768bc）。假資料本來就過不了碩士那條規則，所以這個測試驗的是「原因要寫總表」
- [x] 每日報告列出判斷是總表而停用的來源 -> verify: `uv run pytest tests/test_not_scholarship_db.py -k listing_pages` 與 `tests/test_pipeline_messages.py -k listing`（查詢 red c2c9bb5、green 794ac0e；報告那一行 red edb748f、green c05c84f）
  ```
  tests/test_not_scholarship_db.py -k listing → 3 passed, 5 deselected in 0.47s
  tests/test_pipeline_messages.py -k "breaker or listing" → 2 passed, 14 deselected in 0.02s
  ```
- [x] 實跑：只跑「讀大綱」（短網頁跑整份抽取）＋總表判斷的核對，不寫資料庫，共 NT$1.4 -> verify: 一次性腳本 `probe_listing.py` 的輸出
  ```
  10467 GREAT - Imperial College London Scholarship | outline | listing_page=True  | supported | 引用：Use our tool to find scholarships for Imperial students. We are continuously adding scholarships…
  6321  DTU Tuition Fee Waivers                     | whole   | listing_page=False
  226   Global MINDS European Master…              | whole   | listing_page=False
  45    Interdisciplinary Mathematics               | outline | listing_page=False
  133   Master's programme in Security and Cloud…   | whole   | listing_page=False
  ```
  後 4 個是一頁拆成 7–8 筆的正常來源，都沒有被誤判成總表
- [x] 完整檢查 -> verify: `set -o pipefail; uv run pytest && uv run ruff check . && uv run mypy app`
  ```
  482 passed, 1 warning in 7.03s
  All checks passed!
  Success: no issues found in 126 source files
  ```
- [x] 推上 main、看 CI -> verify: `gh run list --branch main --limit 1`
  ```
  {"conclusion":"success","headSha":"f836851174c94a6800f87e3058084a394bbce675"}
  ```
- [x] 學習卡、`docs/progress.md` -> verify: 檔案已更新（`docs/learning/day-11.md` 第 21 張；第 20 張是架構文件，在 `feat/architecture-docs` 分支）

## 5. 費用

- 實跑檢查約 NT$1
- 之後每次抽取多一個欄位，輸出多幾十個 tokens，可以忽略
- 不重抽現有來源

## 6. Claude 自行決定（小問題，請事後檢查）

1. 總表判斷核對沒通過時只記下來、照常存檔，不停用也不列進「待你確認」：判斷錯會停掉真的獎學金，寧可漏擋；漏掉的還有「連續 3 次抽不到就停用」和每個來源 NT$5 的上限
2. 自動關回放在「新的一輪開始前」，不是每 15 分鐘檢查一次：一天最多一次，關回後就從新的一輪開始，比較好追
3. 停用的判斷用「不在每日檢查裡」（`status` 不是 approved 或 `enabled` 是 false），和總檢查 A6 用同一個條件
4. 報告那一行寫原因與重設指令，你不用另外查
5. 設計草圖寫的「判斷改了就自己打開」不做：停用的來源不在每日檢查裡，不會再重抽，這段永遠用不到（「不是獎學金」那段也一樣）
6. 害斷路器跳開的來源被刪掉時，外鍵會把 `source_id` 設成空白，看起來像「不是單一來源造成的」，所以維持開著、等你重設；刪來源要你同意（段 10），很少發生
7. 「維持開著」的兩個測試在上一個 green 之後才寫，一寫就通過；用暫時拿掉判斷的方式確認它們會失敗
