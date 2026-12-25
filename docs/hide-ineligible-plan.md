# 台灣學生不能申請的獎學金不顯示給訪客：實作計畫（issue #174）

狀態：issue #174 的「做法」就是核准的範圍（2026-12-25）。軌道：一般功能，Gate 1–3。

## 設計草圖

- **資料**：不加欄位。人工標記放在既有的 `extracted["manual"]["not_for_taiwan"] = {"value": true, "evidence": [...], "at": "..."}`。
- **判斷只有一份**：`app/features/scholarships/taiwan.py` 的 `closed_to_taiwan(scope, codes, manual)`：
  `nationality_check("TW", scope, codes) == "fail"`，或人工標記是 true。`unclear`（沒寫、名單不明）不藏，不猜。
- **每日 refresh**（`cycles.py`）：和「這一屆不提供」放同一處，封存、不喚回；之後不符合了，有申請期的照原本規則喚回。
- **存檔**（`extract.write_columns`，重抽與人工修正共用）：上一版不能申請、這一版可以了 → 改回使用中。
  原因：refresh 不喚回「一個申請期都沒有」的封存獎學金，只靠它，隨時可申請、日期未公布的會永遠藏著。改回後 refresh 照其他規則再決定要不要封存。
- **訪客 API**（`api.py`）：列表（含「顯示已封存」、搜尋、國家辨識、0 筆時的出路）、詳細頁、同校同學程清單都排除；詳細頁回 404。
  直接看資料判斷、不看封存狀態，所以重抽到 refresh 之間的空窗也看不到。管理員照舊全部看得到。

| 例子 | 訪客 | refresh |
| --- | --- | --- |
| 只限 `["KZ"]` | 看不到 | 封存 |
| 只限 `["KZ", "TW"]`、所有國籍 | 看得到 | 照申請期 |
| 只限某些國家但沒列出、沒寫 | 看得到 | 照申請期 |
| 國籍沒寫＋人工標記 | 看不到 | 封存 |

**範圍外**：評分、通知的程式（封存的本來就不再評分）；資料表；提示詞；前端；名額類別與單一申請期自己的國籍限制；真實資料庫的 13 筆（PR 寫步驟）。

## 測試

`tests/test_hide_ineligible_db.py`（訪客 API、refresh、重抽）、`tests/test_manual_fields_db.py`（人工標記的重抽與寫入指令）。

## 檢查清單

- [x] 訪客列表（含顯示已封存）看不到不能申請的；有台灣、沒寫的照常；管理員都看得到 -> verify: `cd backend && uv run pytest -q tests/test_hide_ineligible_db.py -k list`

  ```text
  tests/test_hide_ineligible_db.py::test_visitor_list_leaves_out_what_taiwanese_students_cannot_apply_for PASSED
  tests/test_hide_ineligible_db.py::test_visitor_list_does_not_count_hidden_ones_in_the_way_out PASSED
  ```

- [x] 訪客的詳細頁回 404、同校清單不列；管理員照常 -> verify: `cd backend && uv run pytest -q tests/test_hide_ineligible_db.py -k detail`

  ```text
  tests/test_hide_ineligible_db.py::test_visitor_detail_page_of_a_hidden_one_is_not_found PASSED
  tests/test_hide_ineligible_db.py::test_visitor_detail_page_does_not_link_to_hidden_ones PASSED
  ```

- [x] 每日 refresh 封存、不喚回；名單加入台灣後喚回 -> verify: `cd backend && uv run pytest -q tests/test_hide_ineligible_db.py -k refresh`

  ```text
  tests/test_hide_ineligible_db.py::test_refresh_archives_a_hidden_one_until_taiwan_is_on_the_list PASSED
  tests/test_hide_ineligible_db.py::test_refresh_keeps_one_with_an_unknown_nationality PASSED
  ```

- [x] 沒有申請期的，重抽到名單有台灣時也會回來 -> verify: `cd backend && uv run pytest -q tests/test_hide_ineligible_db.py -k extraction`

  ```text
  tests/test_hide_ineligible_db.py::test_a_new_extraction_brings_back_one_without_any_cycle PASSED
  ```

- [x] 人工標記能用 apply_manual.py 寫入、會藏、重抽後保留；不是 true/false 就整批不寫 -> verify: `cd backend && uv run pytest -q tests/test_manual_fields_db.py -k taiwan`

  ```text
  tests/test_manual_fields_db.py::test_a_not_for_taiwan_mark_hides_it_and_survives_the_next_extraction PASSED
  tests/test_manual_fields_db.py::test_a_not_for_taiwan_mark_must_be_true_or_false PASSED
  ```

- [x] 全部檢查 -> verify: `cd backend && uv run pytest -q && uv run pytest -q ../scripts/tests && uv run ruff check . && uv run mypy app`

  ```text
  All checks passed!
  Success: no issues found in 150 source files
  782 passed, 2 warnings in 4.99s
  102 passed in 6.10s
  ```

## 檢查變更

`tests/test_list_archived_db.py` 用訪客身分數「顯示已封存」的筆數，並假設等於全部封存的筆數。規則改變後訪客會少看到不能申請的，前提不成立；改用管理員身分數，斷言不變。

## Agent 自行決定

1. 詳細頁對訪客回 404，和不存在的獎學金一樣。代價：之前分享出去的連結會打不開。
2. 人工標記只接受 true/false；寫 `false` 等於沒標記，不會蓋掉國籍名單的判斷。
