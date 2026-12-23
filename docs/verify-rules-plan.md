# 檢查規則修正計畫：不再把有依據的答案判成「對不上」

使用者 2026-12-22 核准：「計畫和考題費用都可以」。

## 1. 起因
訪客看得到的 60 頁顯示「AI 讀的結果和官網原文對不上」。逐頁讀原文後，多數不是互相矛盾，而是比對太死板、核對的 AI 太嚴，或 AI 沒附引用。那些舊資料已經人工改好（備份在 main checkout 的 `backend/data/backups/fix54-*.json`），這個計畫修的是規則，讓之後抓到的頁面不再誤報。

## 2. 要改什麼
| 項目 | 現在 | 改完 |
| --- | --- | --- |
| 1. 比對原文（`documents/checks.py`） | 分大小寫；引用句尾多一個句點就找不到 | 忽略大小寫與整句引用的句尾標點；數字、日期、用字仍要一樣 |
| 2. 刪節號 | 句點後接 `...`（連續四個點）會切錯、比對失敗 | 連續三個以上的點當成一個刪節號 |
| 3. 核對提示詞（`prompts/verify/6.md`，`verify-6`） | 只寫「要明確」 | 寫清楚第 3 節的算／不算；5.md 保留 |
| 4. 沒過的紀錄（`verify.py`） | 理由與原答案都丟掉 | 存進 `verification`：每個沒過欄位的理由，以及國籍、offered、how_to_apply 被改成 unclear 前的原答案；只供查原因，訪客 API 不回傳 |
| 5. 訪客看到的字（`frontend/src/lib/labels.ts`） | 四種原因同一句 | 依原因分開寫，見第 4 節 |

## 3. 核對 AI 的標準
算有依據：
- 國籍 listed／excluded：原文列出那些國家或群組（國碼和國名是同一件事；另外寫「或永久居民」不影響）
- 國籍 all：原文寫「EU and non-EU」「UK & International」這種合起來就是所有人的說法
- 學位：學程或獎學金名稱寫明 Master、MSc 等
- 截止日：引用有完整日期（含年份），只是沒提適用對象

不算：
- 國籍只寫「international students」「overseas」或學費身分，沒寫國籍
- 引用寫的對象和值互相矛盾，例如引用寫只限 Partner Countries，值卻是 all
- 國家清單只抄到一半、引用沒有國家
- 引用在講別的事（例如申請費、居住地）

## 4. 訪客文字
- `no_evidence`：這一項沒有附上官網原文，請到官網確認
- `quote_not_found`：附上的原文和官網寫法不同，請到官網確認
- `not_supported`：附上的原文不足以確認這一項，請看下面的原文
- `year_not_in_quote`：原文沒寫年份，請到官網確認

## 5. 怎麼避免改錯
- 最大的風險是放太寬。新增 `backend/scripts/verify_cases.py`：固定的真實案例（值、引用、預期算不算），新舊提示詞各跑一次，印出對照表。該過的要過，該擋的一個都不能放行。
- 案例從第 1 節的備份挑，約 25–40 題，過與擋都要有。必含：5602 列出台灣等國（過）、2512 EU and non-EU（過）、2532 European Master（過）、101 與 168 的截止日（過）；4803 Partner Countries 對 all（擋）、3831 international fee paying 對 excluded GB（擋）、3554 只有開頭沒有國家（擋）、661 申請費（擋）、54 只有開放日（擋）。
- 國籍的國碼在舊資料已被清掉，照原文補成案例，並在檔案註明。
- 使用者核准的考題費用：總共 NT$5 以內。程式要印出費用；快到上限就停下來問。
- 案例答錯時改提示詞，不要改案例的預期答案；真的認為預期錯了，停下來問使用者。
- 不重跑舊資料、不改資料庫結構、不改正式資料庫。

## 6. 不做的事
- 「AI 讀的金額和官網原文對不上」（`amounts.py`）是另一個計畫，不要動 `amounts.py` 的規則。
- 不改抽取提示詞。

## 7. 清單
- [x] 大小寫、句尾標點不同仍算找到，改過的數字與日期仍擋下 -> verify: `cd backend && uv run pytest -q tests/test_checks.py`
  ```
  8 passed in 0.01s
  ```
- [x] 句點後接刪節號能比對 -> verify: `cd backend && uv run pytest -q tests/test_checks.py`
  ```
  8 passed in 0.01s
  ```
- [x] 沒過的理由和原答案有存下來，訪客 API 不回傳 -> verify: `cd backend && uv run pytest -q tests/test_verify.py`
  ```
  15 passed, 1 warning in 0.14s
  ```
- [x] 核對提示詞升到第 6 版 -> verify: `cd backend && uv run pytest -q tests/test_prompts.py`
  ```
  16 passed in 0.05s
  ```
- [x] 真實案例新舊版對照，該擋的全部擋下 -> verify: `cd backend && uv run python scripts/verify_cases.py`
  ```
  verify-6：共 47 題，不該放行 0 題、不該擋下 0 題；這次費用 NT$0.52
  ```
  對照表見 PR。
- [x] 四種文字各自正確顯示，附截圖 -> verify: `cd frontend && npm test`
  ```
  Test Files  13 passed (13)
  Tests  71 passed (71)
  ```
- [x] 全部檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm run build && npm test && npm run test:scripts`
  ```
  643 passed, 2 warnings in 20.96s
  All checks passed!
  Success: no issues found in 145 source files
  ✓ built in 899ms
  Tests  71 passed (71)
  tests 77 / pass 77 / fail 0
  ```

## Agent 自行決定
1. **計畫補一項：截止日的值要帶國家群組。** 做考題時發現，`verify.window_value` 只列國碼、不列群組，
   71、93、158 這些頁面送給核對 AI 的是「適用國籍：excluded」或「listed」，後面是空的，AI 不知道是哪些人。
   國籍那一項在 ADR-109 已經修過，截止日漏掉了。改成和國籍一樣列出群組代號。
   使用者 2026-12-23 同意留在 PR #154（選項 A），原話「a」。
2. 拿掉句尾標點後，如果最後是數字，原文的數字也要在那裡結束，避免「January 1.」對到「January 15」。
3. 表格的寬鬆找法只跟著忽略大小寫，不拿掉句尾標點，免得更寬。
4. `reasons` 只存 AI 判斷沒過的理由；程式就能判斷的（例如 `quote_not_found`）狀態本身就是原因，
   重複存的話，之後重算狀態時會留下過期的理由。
5. 考題一題問一次，題目之間不互相影響；每個版本每次最多 NT$1。
6. 考題結果：第 5 版錯 7 題（誤擋 6、誤放 1），第 6 版最後一次 47 題全對。AI 的答案會浮動，所以重複跑：
   第 6 版初稿三輪裡有一輪把 2512「EU and non-EU」當成支持「排除 EU」，補上反例後單獨問 10 次都對。
   全部測試共花 NT$3.79（上限 NT$5）。
7. 已知限制：71 的第二個截止日單獨問會過，但和同一頁的另一個截止日一起問會被擋。官網寫「2026 年 9 月入學」
   卻配「2027 年 5 月截止」，是官網自己矛盾；擋下只會提醒使用者看原文，所以不再調整提示詞。
8. 提示詞裡的例子和部分考題的句子相同（例如 EU and non-EU），所以考題全對不代表沒看過的句子也全對。
9. 沒收進考題的：626、657 原本的引用講的是學費，不是獎學金資格，算不算有依據看法不一。
