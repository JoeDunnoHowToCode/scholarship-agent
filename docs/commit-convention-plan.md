# Commit 與 PR 標題統一規範計畫（選項 A）

**Track**：Everything else（Gates 1–3）  
**決策來源**：使用者於 2026-12-15 選定選項 A（統一英文 Conventional Commits、不動舊歷史、允許說明中夾帶畫面上的中文詞彙）。

## 設計草圖

### 目標與範圍
- **統一格式**：未來所有 commit 訊息與 PR 標題一律採用英文 Conventional Commits（`<type>: <english description>`，可選 `(<scope>)`），允許在英文句子中保留畫面／UI／檔案的中文專有名詞（例如 `feat: add 年份推估 label on list card`）。
- **不動舊歷史**：保留 `main` 既有的歷史 commit，不進行 `git filter-repo` 或 force-push。
- **Out of scope**：不新增 Node/Python 外部套件（如 `commitlint`），不強制在本機安裝 `commit-msg` hook（以 PR squash merge 搭配 CI R6 把關為主）。

### 資料模型與介面
1. `scripts/pr_policy.py`
   - `PullRequest` dataclass 新增欄位 `title: str = ""`（保留預設空字串以維持既有測試相容）。
   - `main()` 從 `pr_event.get("title") or ""` 傳入 `PullRequest(..., title=...)`。
   - `check(pr, issue)` 新增 **R6** 規則：檢查 `pr.title` 必須符合 Conventional Commits，且冒號後的說明主體以英文開頭。
2. `AGENTS.md`
   - 在「專案 Issue 與 PR 細則」補上「**Commit 與 PR 標題**」規範，說明一律使用英文 Conventional Commits，且允許保留畫面上的中文詞彙。
3. GitHub Repo 設定（合併流程）
   - 將 Squash merge 預設 commit title 設為 Pull request title（避免單一 commit PR 與多 commit PR 行為不一致）。

### 邊界情況（Edge cases）
- 允許的 `type`：`feat`、`fix`、`docs`、`style`、`refactor`、`test`、`chore`、`ci`、`build`、`perf`。
- 允許選擇性 scope：例如 `feat(ui): ...`、`fix(pr-policy): ...`。
- 允許英文說明中夾帶中文 UI 詞彙：例如 `feat: show 年份推估 label`。
- 擋下的情況：
  - 空標題或沒有 `<type>:` 前綴（例如 `Fix bug`、`架構瘦身：...`）。
  - 使用中文前綴（例如 `文件：...`）。
  - 冒號後以中文開頭（例如 `feat: 新增更新鈴鐺`）。

## 測試對象與目標檔案

- 目標檔案：`scripts/tests/test_pr_policy.py`
- 測試行為：
  1. PR 標題缺少 Conventional Commits 前綴或為空時，R6 失敗。
  2. PR 標題說明以中文開頭時，R6 失敗。
  3. PR 標題為英文 Conventional Commits（含夾帶畫面中文詞彙、含 scope）時，R6 通過。

## 檢查清單

- [x] PR 標題缺少 Conventional Commits 前綴或為空時，R6 回報失敗 -> verify: `cd scripts && python3 -m pytest tests/test_pr_policy.py -k r6 -q`
  - `uv run --directory ../backend pytest ../scripts/tests/test_pr_policy.py -k r6 -q` -> `3 passed, 19 deselected`
- [x] PR 標題說明以中文開頭時，R6 回報失敗 -> verify: `cd scripts && python3 -m pytest tests/test_pr_policy.py -k r6 -q`
  - `uv run --directory ../backend pytest ../scripts/tests/test_pr_policy.py -k r6 -q` -> `3 passed, 19 deselected`
- [x] PR 標題為英文 Conventional Commits（含夾帶畫面中文詞彙）時，R6 通過 -> verify: `cd scripts && python3 -m pytest tests/test_pr_policy.py -k r6 -q`
  - `uv run --directory ../backend pytest ../scripts/tests/test_pr_policy.py -k r6 -q` -> `3 passed, 19 deselected`
- [x] `AGENTS.md` 補上英文 Conventional Commits 規範 -> verify: `rg -n "Conventional Commits" AGENTS.md`
  - `22:- **Commit 與 PR 標題**：一律使用英文 Conventional Commits...`
- [x] 全部 `pr_policy` 測試通過 -> verify: `cd scripts && python3 -m pytest tests/test_pr_policy.py -q`
  - `uv run --directory ../backend pytest ../scripts/tests/ -q` -> `42 passed in 4.06s`；`ruff check` -> `All checks passed!`

## Agent 自行決定

- R6 檢查放在既有的 `scripts/pr_policy.py`（純 Python 標準函式庫），不另開新 workflow 或安裝外部 `commitlint` 套件，符合專案既有架構且不增加 CI 依賴。
- 檢查條件採用「`<type>` 前綴 ＋ 冒號後第一個字元為英文字母／ASCII 單詞」，而不是禁止所有 CJK 字元，以符合使用者「允許畫面上的中文詞彙」的要求。
