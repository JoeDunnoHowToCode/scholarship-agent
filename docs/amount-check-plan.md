# 金額核對修正計畫：官網寫「免學費」就是 100%

使用者 2026-12-22 核准：「金額計畫可以」。

## 1. 起因
訪客看得到的 69 頁有 84 個警告「AI 讀的金額和官網原文對不上」。其中 54 個是同一種誤報：官網寫免學費，AI 填 `percent=100`、`value` 留空，`amounts.amount_status` 卻要在引用裡找到數字 100，判成 `number_not_in_quote`。

## 2. 要改什麼
- 規則（`backend/app/features/scholarships/amounts.py`）：`percent` 是 100、`value` 是空的，而且引用寫明學費或參加費全免、全額補助，就算有依據。引用仍然要先在原文找得到。
- 其他百分比（10%、50%、75%）照舊要在引用裡找到數字。有填 `value` 的也照舊要找到金額。
- 重算舊資料：新增 `backend/scripts/recheck_amounts.py`，照 `recheck_degrees.py` 的風格（預設試跑、`--apply` 先備份、`--restore`、有倒退就拒絕寫入）。只重算 `verification["amounts"]` 裡因為 100% 而是 `number_not_in_quote` 的項目，不改金額本身、不呼叫 AI。
- 狀態有變的獎學金，`extracted["amount"]` 與 `scholarships.amount` 也用 `amounts.describe()` 重新產生（使用者 2026-12-22 補充，原計畫漏掉）：這兩欄會替沒通過的項目寫「待確認」，不一起改就會和狀態不一致。備份與還原也包含這兩欄；`extracted["amounts"]` 的值、百分比、引用照舊不改。
- `scholarships.amount` 會進搜尋向量的文字（`search/index.py` 的 `embed_row`），之後重建索引時會多算幾筆向量；不在這個任務觸發。
- 大概金額只看有 `value` 的項目，所以列表不應該變；用測試確認。

## 3. 例子
| 引用 | percent | 結果 |
| --- | --- | --- |
| Erasmus Mundus scholarship holders are fully exempt from tuition fees. | 100 | 通過 |
| For these students, the tuition fee is waived. | 100 | 通過 |
| Scholarship holders will not be charged tuition fees | 100 | 通過 |
| Students with scholarship do not pay fees. | 100 | 通過 |
| It pays your tuition and participation costs in full | 100 | 通過 |
| Full tuition fee reduction and £12,000 towards living costs | 100 | 通過 |
| stu­dent par­tic­i­pa­tion costs（有隱形連字號 U+00AD，只寫費用名稱、沒寫由誰付） | 100 | 仍擋下，由規劃 chat 人工處理 |
| Tuition fee can be waived down to 1500 € | 100 | 擋下 |
| a 50% tuition fee waiver | 100 | 擋下 |
| covers part of the tuition fee / partial tuition waiver | 100 | 擋下 |
| Tuition fee reduction of £2,000 | 100 | 擋下 |

## 4. 怎麼避免改錯
- 最大的風險是把部分減免當成全免。引用有部分、最高多少、減到多少、其他百分比的說法時，一律不放行。
- 試跑報告列出每一筆 id、舊狀態、新狀態、引用；逐筆讀過，確認沒有部分減免被放行，結果寫進 PR。
- 不確定的句子寧可繼續警告。

## 5. 不做的事
- 其他 18 頁（數字錯、引用抄錯）由規劃 chat 直接修資料，不在這個 PR。
- 不改抽取提示詞、不改 `documents/checks.py`（issue #149 正在改）。

## 6. 清單
- [x] 全免的句子通過、部分減免仍擋下 -> verify: `cd backend && uv run pytest -q tests/test_amounts.py`
  ```text
  42 passed in 0.19s
  ```
- [x] 重算程式：預設試跑、先備份、可還原、倒退拒絕寫入、不改金額本身 -> verify: `cd backend && uv run pytest -q tests/test_recheck_amounts.py`
  ```text
  3 passed, 1 warning in 0.28s
  ```
- [x] 重算時兩個金額文字欄位跟著狀態更新，備份與還原也包含 -> verify: `cd backend && uv run pytest -q tests/test_recheck_amounts.py`
  ```text
  3 passed, 1 warning in 0.23s
  ```
- [x] 真實資料試跑報告，逐筆讀過 -> verify: `cd backend && uv run python scripts/recheck_amounts.py`
  ```text
  會變的 68 個金額（68 筆獎學金）；倒退 0 個
  只出報告；要寫入請加 --apply
  ```
- [x] 全部檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```text
  633 passed, 2 warnings in 31.88s
  All checks passed!
  Success: no issues found in 145 source files
  ```

## Agent 自行決定
1. 寫明由獎學金支付也算全免（例如 `The scholarship covers the tuition fees`），前提是沒有部分、金額、否定或有條件的說法。原因：真實資料試跑擋下 6 筆倒退，都是規劃 chat 剛人工改成通過的，引用多半是這種寫法；第 3 節擋下 1117 的理由也是「沒寫由誰付」。`help to cover`、`to cover` 這類不確定的仍警告。
2. 只看 `kind` 是學費補助的項目；規則只認英文（目前誤報的引用全是英文）。
3. 重算不讀原文：這兩種狀態表示引用已在原文找到過，拿引用本身重跑規則即可。
4. （已改）原本決定不更新 `scholarships.amount` 那行文字；使用者 2026-12-22 補充後改成要更新，見第 2 節。
5. 試跑數字：68 個會變，比計畫的 54 多，因為 54 只算訪客看得到的頁，程式也重算已封存與重複的；規劃 chat 同時人工修好的已不在內。
