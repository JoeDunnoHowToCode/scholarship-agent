# 用 `orca.yaml` setup 清理已合併的 worktree（issue #122）

軌道：Everything else（Gate 1–3）。計畫核准依據：issue #122（`from-plan`，使用者 2026-12-21 選 A）與同日交辦本任務的指示「依 AGENTS.md 流程完成」。

## 背景（2026-12-21 查證 `/Applications/Orca.app/Contents/Resources/orcad-template/orcad-server.js`）

- Orca 更新 main 時用 `git -c core.hooksPath=/dev/null ... merge --ff-only`，`.githooks/post-merge` 不會跑（issue #122 已查證）。
- `orca.yaml` 從 **repo 路徑（main checkout）** 讀取：`Tue(e,t)` → `TY(t ?? e.path)` → `join(path, "orca.yaml")`。所以要合併並同步到 main checkout 後才生效。
- `scripts.setup` 會被寫成 runner 檔：`#!/usr/bin/env bash` + `set -e` + 腳本內容（函式 `myt`）。**`set -e` 代表任一行失敗，整個 setup 立即以非 0 結束**，所以每一行都要自己吞掉錯誤。
- 環境變數：`ORCA_ROOT_PATH`＝repo 路徑（main checkout）、`ORCA_WORKTREE_PATH`＝新 worktree 路徑（函式 `YLn`）。
- 第一次與每次內容變更後需在 Orca 核准，否則跳過並提示「approve it in Orca or pass --setup run」。

## 設計草圖

`orca.yaml`（repo 根目錄）：

```yaml
scripts:
  setup: |
    cd "$ORCA_ROOT_PATH" || exit 0
    GIT_TERMINAL_PROMPT=0 git fetch --prune --quiet origin || true
    python3 scripts/cleanup_worktrees.py || true
```

- 為什麼 `cd` 到 main checkout：`cleanup_worktrees.py` 只在目前分支是 `main`/`master` 時動作，且用目前目錄跑 git。
- 新 worktree 本身不會被刪：它的分支沒有遠端（不是 `[gone]`），也不在 `git branch --merged main` 裡（從 origin/main 開、可能比本機 main 新）或落在 main 主幹上（「疑似新建」規則），一律跳過。
- 邊界：`ORCA_ROOT_PATH` 沒設 → `cd ""` 留在原地，不是 main 分支 → 腳本直接結束；抓取失敗（沒網路、沒權限）→ `|| true`；python3 不存在或腳本出錯 → `|| true`；`GIT_TERMINAL_PROMPT=0` 避免要密碼時卡住。
- 不在範圍：不改 `cleanup_worktrees.py` 的規則；不刪 `.githooks/post-merge`（手動 `git pull` 仍用得到）；不設 `archive` 等其他 Orca hook。

## 測試

檔案：`scripts/tests/test_orca_setup.py`，目標：`orca.yaml` 的 `scripts.setup`。測試照 Orca 的方式執行：讀 yaml（PyYAML，已在 `uv.lock`，不新增依賴）→ 寫成 `#!/usr/bin/env bash` + `set -e` + 腳本 → 在新 worktree 目錄下、帶 `ORCA_ROOT_PATH`／`ORCA_WORKTREE_PATH` 執行。

## Checklist

- [x] 臨時 repo 中，已 squash 合併且遠端分支已刪除的 worktree 被移除，新 worktree 保留 -> verify: `cd backend && uv run pytest -q ../scripts/tests/test_orca_setup.py -k removes`
  ```
  1 passed in 1.68s
  ```
- [x] 抓取失敗且清理腳本不存在時，setup 仍以 0 結束 -> verify: `cd backend && uv run pytest -q ../scripts/tests/test_orca_setup.py -k exits_zero`
  ```
  （red）assert 128 == 0
  （green，整個檔案）2 passed in 1.73s
  ```
- [x] `docs/worktree-cleanup-hook-plan.md` 記錄 Orca 關掉 git hook、改由 `orca.yaml` setup 觸發 -> verify: `grep -n "orca.yaml" docs/worktree-cleanup-hook-plan.md`
  ```
  10:> **2026-12-21 更新（#122）**：Orca 更新 main 時用 `git -c core.hooksPath=/dev/null ... merge --ff-only`，所有 git hook 都被關掉…改由 repo 根目錄的 `orca.yaml` 的 `scripts.setup` 觸發…
  ```
- [x] 完整測試與檢查通過 -> verify: `cd backend && uv run pytest -q && uv run pytest -q ../scripts/tests && uv run ruff check . && uv run mypy app`（本機：`1 failed, 547 passed`——失敗的是 `tests/test_unreachable_db.py::test_three_failed_days_on_the_real_database`，它拿本機開發資料庫的第一筆來源來測，本分支沒改 `backend/`；`scripts/tests` 51 passed；ruff `All checks passed!`；mypy `Success: no issues found in 140 source files`。CI 乾淨資料庫結果如下）
  ```
  PR #123 CI：backend pass 43s、frontend pass 2m10s、ui pass 1m2s、pr-policy pass 6s
  ```
- [ ] 實測（使用者合併後）：Orca 核准 `orca.yaml` → 開新任務 → 已合併的 worktree 被清掉 -> verify: PR 內的實測步驟

## Agent 自行決定

1. **指令直接寫在 `orca.yaml`，不另開 shell 腳本檔**：只有三行，另開檔案多一層；測試直接讀 yaml，改指令就會被測到。
2. **測試用 PyYAML 解析 `orca.yaml`**：已是 `uv.lock` 裡的間接依賴，不新增依賴；用真正的 YAML 解析才能抓到縮排錯誤。
3. **`cd` 失敗時 `exit 0`**：找不到 main checkout 就什麼都不做，不擋 worktree 建立。
4. **不用 `orca vm env doctor --run-setup` 實跑**：它會在真實 main checkout 刪掉已合併的 worktree；只跑不帶 `--run-setup` 的檢查，結果 `setup.run warn Setup script is configured but has not run here.`，表示 Orca 解析得到 `scripts.setup`。
