# 計畫：5 條畫面規則（issue #170）

狀態：issue #170 的表格就是核准的計畫（使用者 2026-12-24，原話「合併了，170 可以」）。軌道：Bug fix（Gate 1–3）。
不改資料表、不加套件、不改提示詞、不呼叫付費 AI、不動版面。

## 規則與邊界

| # | 規則 | 邊界 | 程式 | 測試 |
| --- | --- | --- | --- | --- |
| 1 | 沒有數字金額、只有學費百分比時，主要金額寫「學費減免 50%」 | 有數字金額照舊；好幾個百分比寫範圍；只有第一年的寫「第一年學費減免」；不是學費的百分比不寫 | `amounts.headline` | `test_amounts.py` |
| 2 | 只給歐盟／歐洲經濟區的錢排到最後，別人也能拿的先顯示（含百分比） | 整句只有歐盟國名與「學生、公民」這類字才算；看不出來的維持現在順序；只有歐盟的錢時照樣顯示 | `amounts.eu_only` | `test_amounts.py` |
| 3 | 開放日只有月日：取不晚於截止日的最近一次，標「年份推估」 | 跨年往前一年；推出來晚於今天是「即將開放」；不存在的日期（2/29）當沒寫開放日，申請期照建；沒有截止日可推時只寫月日 | `cycles.infer_opens_year`、`extract.save_cycles`、`cycles.no_date_sentence` | `test_cycles.py`、`test_save_cycles_db.py`、`test_no_date.py` |
| 4 | 官網明寫 rolling 就先回「隨時可以申請」 | `offered=no`、抓不到仍優先 | `cycles.no_date_reason` | `test_no_date.py` |
| 5 | 開放日已到、沒寫截止日→「已開放，官網沒寫截止日」；獎學金申請期全部已截止→「這一屆已截止」 | 開放超過一年還沒寫截止日的不算已開放；自費（`self_funded`）的申請期不算獎學金的，不讓頁面、排序或「只看開放中」當成開放中 | `cycles.no_date_reason`／`refresh`、`api.cycle_filter`、`find.next_deadline`、`score.describe_cycle`、`ScholarshipDetail.tsx` | `test_no_date.py`、`test_no_date_db.py`、`test_list_filter.py`、`ScholarshipDetail.test.tsx` |

## Agent 自行決定

- 截止日有年份、只有開放日年份是推的（#98、#69）：核對狀態存成 `opens_year_inferred`。截止日照樣算核對通過，不降成待確認；工作台與 Telegram 寫「開放日的年份是推算的」，訪客照 issue #120 看不到這句。
- AI 填的截止年份不在引用裡（例如原文寫 20XY）時，它填的開放年份也丟掉，一起重新推算。
- 原因代碼新增 `open_no_deadline`、`closed`，存在現有的 `no_date_reason` 欄位。
- 已存的資料用新的 `backend/scripts/fill_opening_years.py` 補開放日，不重建整個申請期。
- 自費的申請期在詳細頁照樣列出，狀態寫「自費入學開放中」。
- `EU scholarship holders` 不算只給歐盟人：可能是「拿歐盟獎學金的人」。

## Checklist

- [x] 只有百分比時顯示學費減免 -> verify: `cd backend && uv run pytest -q tests/test_amounts.py`
  50 passed
- [x] 非歐盟拿得到的錢先顯示 -> verify: `cd backend && uv run pytest -q tests/test_amounts.py`
  50 passed
- [x] 開放日年份用截止日推算並標出來 -> verify: `cd backend && uv run pytest -q tests/test_cycles.py tests/test_save_cycles_db.py tests/test_notification_rules.py`
  25 passed
- [x] 沒有截止日可推時仍寫開放的月日 -> verify: `cd backend && uv run pytest -q tests/test_no_date.py`
  36 passed
- [x] 明寫隨時可申請時優先 -> verify: `cd backend && uv run pytest -q tests/test_no_date.py`
  36 passed
- [x] 已開放但沒寫截止日 -> verify: `cd backend && uv run pytest -q tests/test_no_date.py`
  36 passed
- [x] 全部截止、只剩自費窗口時寫這一屆已截止 -> verify: `cd backend && uv run pytest -q tests/test_no_date_db.py tests/test_list_filter.py`
  4 passed
- [x] 詳細頁的申請時間寫出這一屆已截止 -> verify: `cd frontend && npx vitest run src/pages/ScholarshipDetail.test.tsx`
  15 passed (15)
- [x] 已存資料只補開放日，可還原 -> verify: `cd backend && uv run pytest -q tests/test_fill_opening_years_db.py`
  2 passed
- [x] 全套後端、前端、ruff、mypy
  後端 330 + 428 = 758 passed（分兩個測試資料庫同時跑）、scripts/tests 102 passed、vitest 79 passed、ruff All checks passed、mypy 149 source files 沒有問題、npm run build 成功
  npm run test:scripts：本機 74 pass、10 fail，全是首頁等 Google 字型主機逾時（networkidle 30 秒），以 CI 的結果為準

## 合併後（在 main checkout，由使用者或規劃對話執行）

    cd backend
    uv run python scripts/fill_opening_years.py            # 只列出，應該是 21 個左右
    uv run python scripts/fill_opening_years.py --apply    # 先備份再寫入
    uv run python -m app.features.scholarships.cycles      # 更新狀態與沒有申請期的原因

不要用 `extract --cycles-only`：在真實資料的複本上試跑，它會把 50 筆已下架（`gone`）的獎學金重新放上列表，還把 #27 已截止的日期推到明年（既有問題，不在這個 PR 修）。
上面三行在同一份複本試跑：補 21 個開放日，使用中維持 312 筆，issue 列的例子都變正確。
