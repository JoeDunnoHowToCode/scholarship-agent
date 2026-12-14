# `main` 自動同步 Hook 計畫（`.agents/hooks.json`）

狀態：使用者已核准方案 1（2026-12-14），對應 Issue `#42`（`from-plan`）。軌道：一般功能（Gate 1–3）。

---

## 設計草圖（Design Sketch）

### 1. 資料模型與公開介面（`scripts/auto_sync_main.py`）

僅使用 Python 標準函式庫，不新增任何外部套件依賴：

- `SyncResult(status: Literal["skipped", "up_to_date", "updated", "diverged", "error"], message: str | None = None)`
- `sync_main(repo_root: Path, *, cooldown_seconds: int = 600, fetch_timeout: float = 6.0, now: float | None = None) -> SyncResult`
  - 安全鎖檢查順序（任一不符即回 `skipped`，不聯網、不動工作樹）：
    1. 冷卻檔 `<git_dir>/.auto-sync-main-ts` 距今未滿 `cooldown_seconds`（預設 600 秒）→ `skipped`
    2. 目前不在 `main` 分支（含 detached HEAD）→ `skipped`
    3. 偵測到進行中的 git 操作（`MERGE_HEAD`、`REBASE_HEAD`、`rebase-merge`、`rebase-apply`、`CHERRY_PICK_HEAD`）→ `skipped`
    4. `git status --porcelain` 非空（有未提交修改或未追蹤檔案）→ `skipped`
    5. 無 `origin` 遠端 → `skipped`
  - 通過安全鎖後先更新 `<git_dir>/.auto-sync-main-ts`（即使斷網也不會每輪重試拖慢），執行 `git fetch origin main --quiet`（帶 `GIT_TERMINAL_PROMPT=0` 與 `timeout=6s`）：
    - `ahead == 0, behind == 0` → `up_to_date`
    - `ahead == 0, behind > 0` → `git merge --ff-only origin/main`，回 `updated` 並附訊息（舊 SHA → 新 SHA、更新筆數）
    - `ahead > 0, behind > 0` → 不合併，回 `diverged` 並附提醒訊息
    - 任何逾時／斷網／git 錯誤 → fail-open 回 `error`（不阻斷對話）
- `handle_hook(payload: dict[str, object], repo_root: Path, ...) -> dict[str, object]`
  - 若 `payload.get("invocationNum", 0) != 0`（同輪工具呼叫中途）立即回 `{}`，完全不碰 git。
  - 僅於 `updated` 或 `diverged` 時回嚴格 `PreInvocationHookResult`：
    `{"injectSteps": [{"systemMessage": {"systemMessage": "<訊息>"}}]}`；其餘狀態回 `{}`。
- `main(...) -> int`：從 `stdin` 讀 JSON（空字串或壞 JSON 皆 fail-open 回 `{}`）、`stdout` 永遠只輸出合法單行 JSON、永遠 `exit 0`。

### 2. Hook 設定檔（`.agents/hooks.json`）

- 掛載 Antigravity `PreInvocation` hook，工作目錄為 `.agents/`，執行 `python3 ../scripts/auto_sync_main.py`（`timeout: 10`）。

### 3. 邊界條件（Edge Cases）

- **CWD 在 repo 外層**（例如預設工作目錄在上一層）：腳本以 `Path(__file__).resolve().parents[1]` 定位所屬 repo（在 linked worktree 中也會定位到該 worktree，並因不在 `main` 而自動跳過）。
- **冷卻時間戳不弄髒工作樹**：存在 `<git_dir>/.auto-sync-main-ts`（位於 `.git/` 內，git 永遠不會追蹤）。
- **斷網或認證卡住**：設 `GIT_TERMINAL_PROMPT=0` 與 6 秒逾時，外層 hook `timeout: 10`，失敗時 fail-open 回 `{}`。
- **本機與遠端分歧**：絕不執行普通 merge／rebase／reset，只透過 `systemMessage` 提醒使用者手動處理。

### 4. 不在本次範圍（Out of Scope）

- 不在功能分支自動同步、不自動 `git stash` 或 `rebase`。
- 不在 hook 內重跑 `.agents/environment.json` 的依賴安裝或 Docker 啟動。
- 不修改 `.githooks/`（保留既有 `pre-commit` 與 `post-merge`）或 GitHub Actions workflow。

---

## Agent 自行決定（非門檻細節）

1. 冷卻時間預設 600 秒（10 分鐘），可由環境變數 `AUTO_SYNC_COOLDOWN_SECONDS` 調整（輸入無效或負數時回退預設 600 秒）。
2. 使用 `git fetch origin main --quiet` 搭配 `git merge --ff-only origin/main` 取代 `git pull`，少一次遠端連線且不依賴本機 upstream tracking 設定。

---

## 需要核准的項目（門檻）

- **門檻 8（新的全專案規矩）**：新增 `.agents/hooks.json` 於所有支援 Antigravity hook 的環境啟用 `PreInvocation` 自動同步（使用者已於 2026-12-14 選定方案 1 並核准計畫）。

---

## 測試範圍與目標檔案

- 測試檔案：`scripts/tests/test_auto_sync_main.py`
- 目標模組：`scripts/auto_sync_main.py`、`.agents/hooks.json`
- 測試方式：以 `tmp_path` 建立真實本機 bare `origin` 與 clone repo 做端對端單元測試，不 mock 內部模組。

---

## Checklist

- [x] `handle_hook` 在 `invocationNum != 0` 時直接回 `{}` 且不執行 git 檢查；壞 JSON／空 stdin 亦 fail-open 回 `{}` -> verify: `uv run --directory backend pytest -q ../scripts/tests/test_auto_sync_main.py -k "non_zero_invocation or invalid_input"`
  ```text
  ..                                                                       [100%]
  2 passed, 7 deselected in 0.03s
  ```
- [x] 安全鎖生效：非 `main` 分支、有未提交修改、有未追蹤檔案、或有進行中 merge/rebase 時一律跳過且不更動 `HEAD` -> verify: `uv run --directory backend pytest -q ../scripts/tests/test_auto_sync_main.py -k safety_locks`
  ```text
  ..                                                                       [100%]
  2 passed, 7 deselected in 0.80s
  ```
- [x] 乾淨 `main` 落後 `origin/main` 時快轉更新 `HEAD`、寫入 `.git/.auto-sync-main-ts`（工作樹維持乾淨），並回傳合法 `PreInvocationHookResult` 通知訊息；已在最新時靜默回 `{}` -> verify: `uv run --directory backend pytest -q ../scripts/tests/test_auto_sync_main.py -k fast_forward`
  ```text
  .                                                                        [100%]
  1 passed, 8 deselected in 0.67s
  ```
- [x] 冷卻時間內（`< 600s`）不重複聯網檢查，超過冷卻時間才再次同步；`main` 與 `origin/main` 分歧時不覆寫且回傳分歧提醒訊息；遠端失敗時 fail-open 回 `{}` -> verify: `uv run --directory backend pytest -q ../scripts/tests/test_auto_sync_main.py -k "cooldown or diverged or fail_open"`
  ```text
  ...                                                                      [100%]
  3 passed, 6 deselected in 1.21s
  ```
- [x] `.agents/hooks.json` 格式符合 `PreInvocation` 規格，且從 `.agents/` 實際執行設定的 `command` 通過驗證 -> verify: `uv run --directory backend pytest -q ../scripts/tests/test_auto_sync_main.py -k hooks_json`
  ```text
  .                                                                        [100%]
  1 passed, 8 deselected in 0.13s
  ```
- [x] 專案完整測試與靜態檢查通過 -> verify: `uv run --directory backend pytest -q ../scripts/tests tests && uv run --directory backend ruff check ../scripts app && uv run --directory backend mypy app`
  ```text
  534 passed, 1 warning in 17.44s
  All checks passed!
  Success: no issues found in 128 source files
  ```
