# 官網擋通用工具名稱時，改報自己的名字再試一次：實作計畫（2026-12-25，issue #176）

狀態：issue #176 就是核准範圍（使用者 2026-12-25 原話：「試試看B」），修改 ADR-028 → ADR-169。**程式完成（2026-12-25）**。軌道：一般功能，Gate 1–3。

## 1. 設計草圖

- 介面不變：`HttpFetcher.get(url, etag, last_modified)`，呼叫端（來源檢查、PDF 補抓、發掘 agent）都不用改
- 名字：預設是 httpx 的 `python-httpx/…`；自己的名字是 `Mozilla/5.0 (compatible; scholarship-agent/1.0)`；對照表 `OWN_NAME_BY_SITE` 指定 cambridgetrust.org 用 `scholarship-agent/1.0`
- 資料：不改資料表。`HttpFetcher` 的記憶體多記「哪些網站要用自己的名字」；robots.txt 的快取改成「網站＋名字」一份

| 預設名稱遇到 | 做法 |
| --- | --- |
| robots.txt 回 403／5xx | 用自己的名字重讀 robots.txt；讀得到就遵守它，頁面直接用自己的名字抓 |
| robots.txt 兩個名字都回 403／5xx | 名字不是原因，照原本的規則走（403 視為允許、5xx 這次不抓） |
| 頁面回 403 | 用自己的名字重讀 robots.txt，允許才再抓一次頁面，帶同樣的 ETag／Last-Modified |
| 429、真人驗證（不管狀態碼） | 不換名字，照原本的規則停下 |

- 換名字後：成功就回傳並記住這個網站；還是 403、連線被切斷、robots.txt 讀不到，都算 403 被擋；robots.txt 禁止我們的名字，算「robots.txt 禁止」
- 同一頁每個名字最多一次，總共最多兩次；每次請求（含重讀 robots.txt）照樣限速並遵守 Crawl-delay
- 清標記：`scripts/clear_403_marks.py` 預設只列出，`--apply` 才清 `manual_reason`、`retry_on`、`last_checked_at`（清掉檢查時間，下一輪才會馬上排到）

不在範圍：From 標頭、跨程序記住名字、轉址後另一個網站的 robots.txt（現況就沒檢查）。

## 2. 測試對象

網路用 `httpx.MockTransport` 的假網站；`tests/test_own_name.py`（抓取器）、`tests/test_clear_403_marks_db.py`（清標記，測試資料庫 `scholar_t176`）。

## 3. 檢查清單

指令都在 `backend/` 執行，`T` 是 `uv run pytest -q tests/test_own_name.py -k`。

- [x] 403 時換自己的名字再試一次，ETag 照帶；還是 403 就標記，總共兩次 -> verify: `T "403_page"`
  - 2 passed（紅：BlockedError: 403；沒有第二次請求）
- [x] robots.txt 禁止我們的名字就不抓 -> verify: `T "forbids"`
  - 1 passed（紅：DID NOT RAISE BlockedError）
- [x] 429、真人驗證不換名字 -> verify: `T "never_switch"`
  - 2 passed（紅：真人驗證頁也換了名字；429 那一題本來就會過）
- [x] 換名字後連線被切斷，算 403 被擋 -> verify: `T "cut"`
  - 1 passed（紅：RemoteProtocolError）
- [x] robots.txt 回 403／5xx 時換名字；兩個名字都不行就照原本規則 -> verify: `T "robots_refuses"`
  - 4 passed（紅：502 時 TemporaryFetchError 等 4 failed）
- [x] 同一次執行記住要用自己名字的網站 -> verify: `T "remembers"`
  - 1 passed（紅：第二頁又先用預設名稱）
- [x] 換名字後 robots.txt 是真人驗證頁，不算讀得到（實作時檢查程式發現，補測試） -> verify: `T "human_check"`
  - 3 passed，含 never_switch 的 2 個（紅：用自己的名字抓了頁面）
- [x] cambridgetrust.org 用短名字 -> verify: `T "cambridge"`
  - 2 passed（紅：BlockedError: 403）
- [x] 清 403 標記，預設只列出 -> verify: `uv run pytest -q tests/test_clear_403_marks_db.py`
  - 2 passed（紅：空殼沒有列出、沒有排到今天）
- [x] 全部檢查 -> verify: `uv run pytest -q && uv run pytest -q ../scripts/tests && uv run ruff check . && uv run mypy app`
  - 789 passed；102 passed；All checks passed!；Success: no issues found in 149 source files

## 4. Agent 自行決定

1. 換名字後連線被切斷算 403，不算網路錯誤：否則背景工作會一直重試，超過「總共最多兩次」
2. 比對 robots.txt 時用 `scholarship-agent`，不用整串：整串裡的 `Mozilla` 會誤配到寫給別人的規則
3. 真人驗證頁回 403 時，標記的原因照舊是 403（ADR-116 的 30 天再試不變），只是不換名字
4. 清標記不做備份與還原：標記清錯了，下次檢查還是被擋就會自動標回來；列出時會印出舊值
