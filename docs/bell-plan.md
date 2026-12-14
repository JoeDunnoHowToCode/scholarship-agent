# 階段 4：更新鈴鐺計畫（Issue #40）

## 已核准決定

- **1B**：在 Postgres `scholarships` 資料表新增 `changes_seen_at TIMESTAMPTZ NULL`，不靠瀏覽器 `localStorage`。
- **4A**：遷移時將既有獎學金的 `changes_seen_at` 回填 `NOW()`，避免上線時歷史變更全亮紅點。
- **5A**：獨立一個 Alembic 遷移（只含 `scholarships.changes_seen_at`，不含已延後的段 2 `gate_log`）。
- **Option A（2026-12-14）**：鈴鐺只追蹤 `NOTIFIED_FIELDS`（`windows`、`nationality_scope`、`nationalities`、`degrees`）且通過 `describe_change` 過濾的變更，與詳情頁「變更紀錄」分頁完全一致。

## 設計草圖

### 資料模型
- `scholarships.changes_seen_at`: `TIMESTAMPTZ NULL`（ORM `Mapped[datetime | None] = mapped_column(DateTime(timezone=True))`）。
- 未讀語意：對同一筆獎學金的 `Change` 列，若 `field IN NOTIFIED_FIELDS`、`(changes_seen_at IS NULL OR changed_at > changes_seen_at)`，且 `describe_change(field, old_value, new_value, today=today) is not None`，該筆變更視為「未讀（unseen）」；只要有至少一筆未讀變更，該獎學金即 `has_unseen_changes = True`。

### API 介面契約
1. `ScholarshipRow`（列表頁單筆，位於 `backend/app/features/scholarships/api.py`）：
   - 新增 `has_unseen_changes: bool = False`
2. `ChangeOut`（詳情頁單筆變更）：
   - 新增 `unseen: bool = False`
3. `ScholarshipDetail`（詳情頁回應）：
   - 新增 `has_unseen_changes: bool = False`
4. 新增端點 `POST /api/scholarships/{scholarship_id}/seen -> SeenOut`：
   - 回應 `SeenOut(seen_at: datetime)`，將該獎學金 `changes_seen_at` 設為 `datetime.now(UTC)` 並提交。
   - 若 `scholarship_id` 不存在，回傳 `404`。

### 避免 N+1 與維持 GET 冪等
- `list_scholarships`：以單次批次 SQL 撈出當前頁候選 `scholarship_id` 對應的 `Change`（篩選 `field IN NOTIFIED_FIELDS` 且 `(changes_seen_at IS NULL OR changed_at > changes_seen_at)`），在 Python 端用 `describe_change` 計算有實質未讀變更的 `set[int]`，不逐筆查詢 DB。
- `read_scholarship`：維持 `GET` 唯讀與冪等，不直接改寫 `changes_seen_at`，讓使用者第一次點進詳情頁時仍能看到對應變更列上的「新」標記。
- 前端 `ScholarshipDetail.tsx`：取得詳情資料且 `has_unseen_changes === true` 時，以 `useEffect`（每個 `id` 只呼叫一次）呼叫 `POST /api/scholarships/{id}/seen`，成功後使 `["scholarships"]` query cache 失效，返回列表頁即熄燈。

### 邊界情況
- `changes_seen_at IS NULL`：所有既有通過 `describe_change` 的 `NOTIFIED_FIELDS` 變更都算未讀（例如全新抽到的獎學金或首次產生變更）。
- 非通知欄位（例如 `amount`、`categories`、`requirements`）或已過期的截止日變更（`describe_change` 回傳 `None`）：不會亮起鈴鐺。
- 標記已讀後若同日或之後又有新的 `NOTIFIED_FIELDS` 變更（`changed_at > changes_seen_at`）：鈴鐺會重新亮起。

### 不在本範圍（Out of Scope）
- 不修改 Telegram 通知寄送邏輯。
- 不實作段 2 `sources.gate_log`。
- 不對未追蹤欄位顯示紅點或另設通知設定頁。

## 測試範圍與對象

全部後端測試集中於 `backend/tests/test_bell_db.py`，透過 `TestClient(app)` 與 `NoCommit` 交易回滾搭配本機真實 PostgreSQL 測試公開 HTTP 行為（不 mock 內部模組）：

1. `test_unseen_notified_change_lights_bell_on_list_and_detail`：happy path，在 `changes_seen_at` 之後新增有效 `NOTIFIED_FIELDS` 變更，驗證列表 `has_unseen_changes=True`、詳情 `has_unseen_changes=True` 與 `changes[0].unseen=True`。
2. `test_non_notified_or_past_deadline_changes_do_not_light_bell`：邊界，非通知欄位變更與已過期截止日變更均不亮燈。
3. `test_null_changes_seen_at_treats_existing_notified_change_as_unseen`：邊界，`changes_seen_at=None` 時既有有效變更仍視為未讀。
4. `test_mark_changes_seen_turns_off_bell`：happy path + 邊界，呼叫 `POST /api/scholarships/{id}/seen` 後列表與詳情皆轉為已讀；再寫入更晚的 `changed_at` 變更則重新亮燈。
5. `test_mark_changes_seen_returns_404_for_missing_scholarship`：錯誤案例，不存在的 `scholarship_id` 回傳 `404`。

## 檢查清單

- [x] 手寫並套用 `e7b2c4d9a1f0_scholarships_changes_seen_at.py` 遷移 -> verify: `cd backend && uv run alembic upgrade head && uv run alembic current`
  ```text
  INFO  [alembic.runtime.migration] Running upgrade d4f1a7c2b8e3 -> e7b2c4d9a1f0, scholarships 加 changes_seen_at，並把既有獎學金回填為 NOW()（4A、5A）
  e7b2c4d9a1f0 (head)
  ```
- [x] TDD 切片 1：列表與詳情未讀判定（RED -> GREEN） -> verify: `cd backend && uv run pytest tests/test_bell_db.py -k "not mark_changes_seen"`
  ```text
  RED (commit 1811fbc): 3 failed in 7.74s (AssertionError: has_unseen_changes missing)
  GREEN (commit 912ea43): 3 passed in 1.80s
  ```
- [x] TDD 切片 2：`POST /api/scholarships/{id}/seen` 標記已讀（RED -> GREEN） -> verify: `cd backend && uv run pytest tests/test_bell_db.py`
  ```text
  RED (commit c473137): 1 failed, 1 passed, 3 deselected in 1.05s (assert 404 == 200)
  GREEN (commit 8ab748e): 5 passed in 2.22s
  ```
- [x] 前端 OpenAPI client 生成與列表/詳情更新鈴鐺 UI 建置 -> verify: `cd frontend && npm run gen:api && npm run build`
  ```text
  openapi.json -> src/api/schema.d.ts [85.3ms]
  tsc --noEmit && vite build -> ✓ built in 348ms
  ```
- [x] 後端完整檢查（pytest / ruff / mypy） -> verify: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`
  ```text
  500 passed, 1 warning in 21.14s
  All checks passed!
  Success: no issues found in 128 source files
  ```
- [x] PR UI 截圖（列表頁＋詳情頁含手機與桌面共 4 張）並還原 DB 測試資料 -> verify: `cd frontend && node scripts/screenshot.mjs --pr 41 ...`
  ```text
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-41/home-desktop.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-41/home-mobile.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-41/scholarships-567-desktop.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-41/scholarships-567-mobile.png
  RESTORED changes_seen_at = 2026-12-14T07:25:02.486308+00:00
  ```

## Agent 自行決定

- **遷移編號與函式命名**：選用明確語義檔名 `e7b2c4d9a1f0_scholarships_changes_seen_at.py`、批次查詢函式 `unseen_scholarship_ids`、已讀端點回應模型 `SeenOut`。
- **已讀觸發時機**：採用「進詳情頁時前端發 `POST /seen`」而非在 `GET` 順便寫入，保留詳情頁「新」標記可見性且符合 HTTP `GET` 冪等原則。
- **前端防重複呼叫**：在 `ScholarshipDetail.tsx` 以 `useRef` 記錄已送出已讀請求的 `scholarship_id`，避免 React strict mode 或重新整理同一資料時重複發請求。
