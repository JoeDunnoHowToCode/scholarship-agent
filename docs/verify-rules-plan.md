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
- [ ] 大小寫、句尾標點不同仍算找到，改過的數字與日期仍擋下 -> verify: `cd backend && uv run pytest -q tests/test_checks.py`
- [ ] 句點後接刪節號能比對 -> verify: `cd backend && uv run pytest -q tests/test_checks.py`
- [ ] 沒過的理由和原答案有存下來，訪客 API 不回傳 -> verify: `cd backend && uv run pytest -q tests/test_verify.py`
- [ ] 核對提示詞升到第 6 版 -> verify: `cd backend && uv run pytest -q tests/test_prompts.py`
- [ ] 真實案例新舊版對照，該擋的全部擋下 -> verify: `cd backend && uv run python scripts/verify_cases.py`
- [ ] 四種文字各自正確顯示，附截圖 -> verify: `cd frontend && npm test`
- [ ] 全部檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm run build && npm test && npm run test:scripts`

## Agent 自行決定
（實作時記在這裡）
