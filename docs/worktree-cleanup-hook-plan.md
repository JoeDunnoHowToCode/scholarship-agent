# 合併後自動清理 Worktree Hook 計畫（`.githooks/post-merge`）

## 背景與現況（實查結果）

- Repo：`/Users/joe/Develop/scholarship-agent`
- 既有 hook 設定：`core.hooksPath = .githooks`（目前已有 `.githooks/pre-commit` 跑 `gitleaks`）
- 目前本機有 2 個額外 worktree：`scholarship-agent-gemini-md`（`docs/add-gemini-md`）與 `scholarship-agent-slim-layer1`（`feat/slim-down-layer1`）
- 目標：當你在本機 `main` 執行 `git pull` / `git merge` 時，`.githooks/post-merge` 自動呼叫 Python 腳本，安全移除「已合併且 working tree 完全乾淨」的殘留 worktree。

> **2026-12-21 更新（#122）**：Orca 更新 main 時用 `git -c core.hooksPath=/dev/null ... merge --ff-only`，所有 git hook 都被關掉，`post-merge` 在 Orca 路徑上從不執行（PR #109、#111 合併後 worktree 沒被清就是這個原因）。改由 repo 根目錄的 `orca.yaml` 的 `scripts.setup` 觸發：Orca 每次建立 worktree 時，到 `$ORCA_ROOT_PATH`（main checkout）執行 `git fetch --prune origin` 與 `scripts/cleanup_worktrees.py`，失敗也以 0 結束。`post-merge` 保留給手動 `git pull`。詳見 `docs/orca-setup-cleanup-plan.md`。

---

## 設計草圖（Design Sketch）

### 1. 檔案與介面

1. **`scripts/cleanup_worktrees.py`**（純 Python 標準函式庫，對齊 `scripts/pr_policy.py` 與 `scripts/gemini_review.py`）
   - 資料模型：
     - `Worktree(path: str, branch: str | None, is_main: bool, is_dirty: bool, upstream_gone: bool)`
     - `Plan(removable: list[Worktree], skipped: list[tuple[Worktree, str]])`
   - 核心純函式（皆可單元測試）：
     - `parse_worktree_porcelain(output: str) -> list[tuple[str, str | None]]`：解析 `git worktree list --porcelain`（第一筆為主 repo，其餘為 linked worktree；detached HEAD 的 `branch` 為 `None`）
     - `select_removable(worktrees: list[Worktree], merged_branches: set[str], cwd: str) -> Plan`：
       - **安全規則（缺一不可）**：
         1. 絕不移除主 repo（`is_main == True`）
         2. 絕不移除目前所在目錄或其父／子目錄（避免刪掉正在使用的 shell CWD）
         3. 絕不移除 detached HEAD（`branch is None`）或 `main` / `master`
         4. 必須確認已合併：`branch in merged_branches`（一般 merge）**或** `upstream_gone == True`（GitHub 合併後刪除遠端分支，支援 Squash / Rebase merge）
         5. 必須完全乾淨：`is_dirty == False`（`git status --porcelain` 為空；有未提交或未追蹤檔案一律跳過並印出原因，**絕不使用 `--force`**）
   - CLI 進入點 `main(argv)`：
     - 支援 `--dry-run`（只印出會移除／跳過哪些 worktree，不真的刪）
     - 只在目前分支為 `main`（或 `master`）時執行，避免在 feature branch 內 `git pull` 誤觸發
     - 實際移除使用 `git worktree remove <path>`（不加 `--force`）→ 接著 `git worktree prune` → 再嘗試刪掉對應本機分支（已一般合併用 `git branch -d`，`upstream_gone` 則用 `git branch -D` 並僅限前面已確認乾淨且成功 remove worktree 的分支）
     - 任一 worktree 移除失敗不中斷 `git pull`，只印警告訊息（fail-open，不破壞日常 `git pull`）

2. **`.githooks/post-merge`**（可執行檔 `chmod +x`）
   - 在 `git pull` / `git merge` 後自動觸發：
     - 確認目前在 `main` 分支，才呼叫 `python3 scripts/cleanup_worktrees.py`
     - 若 `python3` 不存在則靜默跳過不影響 `git pull`

### 2. 邊界條件（Edge Cases）

- **Squash merge / Rebase merge**：`git branch --merged main` 抓不到，改靠 `upstream_gone`（`git for-each-ref --format="%(refname:short) %(upstream:track)" refs/heads` 出現 `[gone]`）精準識別
- **有未提交修改或未追蹤檔案（含 `.env` / 截圖）**：`is_dirty == True` → 強制跳過並印出「跳過 <path>：有未提交或未追蹤變更」，絕不丟資料
- **Shell 正待在目標 worktree 裡**：`cwd` 位於該 worktree 內 → 跳過不刪
- **Detached HEAD worktree**：沒有分支名 → 跳過不刪
- **在 feature branch 跑 `git pull`**：非 `main` 分支 → 直接結束不做任何事

### 3. 不在本次範圍（Out of Scope）

- 不動 `.githooks/pre-commit`
- 不自動對遠端執行 `git fetch --prune`（避免 `post-merge` 卡網路；若要連遠端已刪分支也即時偵測，建議搭配 `git config --global fetch.prune true`，之後每次 `git pull` 本身就會自動 prune）。2026-12-19 起改為在 hook 內先 `fetch --prune`（見 #105），因為 Orca 只抓 `main`，看不到 `[gone]`。
- 不修改 GitHub Actions workflow

---

## Agent 自行決定

1. **不在 `post-merge` 裡額外跑 `git fetch --prune`**：`git pull` 已經聯網一次，只要把 `fetch.prune` 設為 `true` 就能零延遲拿到 `[gone]` 狀態。2026-12-19 起改為在 hook 內先 `fetch --prune`（見 #105），因為 Orca 只抓 `main`，看不到 `[gone]`。
2. **邏輯放進 `scripts/cleanup_worktrees.py`、hook 只做薄呼叫**：與專案既有的 `scripts/pr_policy.py`、`scripts/gemini_review.py` 風格一致，且純函式可直接用 `pytest` 做 TDD。

---

## 測試範圍與目標檔案

- 測試檔案：`scripts/tests/test_cleanup_worktrees.py`
- 目標模組：`scripts/cleanup_worktrees.py`
- Hook 檔：`.githooks/post-merge`（驗證執行權限與 `--dry-run` 實跑）

---

## Checklist

- [x] `parse_worktree_porcelain` 正確解析主 repo、linked worktree 與 detached HEAD -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_cleanup_worktrees.py -k parse`
  ```
  scripts/tests/test_cleanup_worktrees.py .                                [100%]
  1 passed in 0.00s
  ```
- [x] `select_removable` 只選中「已合併（一般或 upstream gone）且乾淨、非主 repo、非 CWD、非 main」的 worktree，其餘全部進 skipped 並附原因 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_cleanup_worktrees.py -k select`
  ```
  scripts/tests/test_cleanup_worktrees.py ..                               [100%]
  2 passed in 0.00s
  ```
- [x] `.githooks/post-merge` 具備可執行權限且 `scripts/cleanup_worktrees.py --dry-run` 可在真實 repo 正常執行 -> verify: `cd /Users/joe/Develop/scholarship-agent && test -x .githooks/post-merge && python3 scripts/cleanup_worktrees.py --dry-run`
  ```
  [worktree-cleanup] 跳過 /Users/joe/Develop/scholarship-agent-gemini-md（分支 docs/add-gemini-md 尚未合併）
  [worktree-cleanup] 跳過 /Users/joe/Develop/scholarship-agent-slim-layer1（分支 feat/slim-down-layer1 尚未合併）
  [worktree-cleanup] 跳過 /Users/joe/Develop/scholarship-agent-slim-layer2（分支 feat/slim-down-layer2 尚未合併）
  ```
- [x] 專案完整測試與檢查通過 -> verify: `cd /Users/joe/Develop/scholarship-agent/backend && uv run pytest -q ../scripts/tests tests && uv run ruff check . && uv run mypy app`
  ```
  522 passed, 1 warning in 7.38s
  All checks passed!
  Success: no issues found in 129 source files
  ```
