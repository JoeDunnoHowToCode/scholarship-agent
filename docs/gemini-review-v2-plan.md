# Gemini PR 審查 v2 升級計畫（拉近至 Claude 水準，為移除 Claude 做準備）

## 背景與實測動機

依 `scholarship-agent` 累積的 8 支真實 PR 實測結果，v1 的 `gemini-review` 在安全漏洞（#34）、架構盲點（#47）與空心測試規則（#37）表現穩定，但暴露出 3 個與 `claude-review` 的具體差距：
1. **看不到 diff 外的檔案**（PR #45 漏抓 `docs/agent-workflow-plan.md` 與 `pr-policy.yml` 漏更新）。
2. **規則缺少 `scope` / `missed-update` / `new-convention`**（PR #45 未比對 issue 目標與實作方向相反）。
3. **隱晦邊界邏輯未做反例推演**（PR #35 漏抓 0-commit 新分支被誤刪），以及 **純文件 PR 過嚴**（PR #47 把計畫建議打 6 分擋了兩輪）。

本計畫在**維持「1 PR = 1 次免費 REST API 請求」**的前提下，於 Python 端預抓相關上下文並補齊審查維度，拉近至接近 Claude 的審查品質。

---

## 設計草圖（Design Sketch）

### 1. 模組與介面變更（`scripts/gemini_review.py`）

1. **`is_docs_only(changed_files: list[str]) -> bool`**
   - 若 `changed_files` 非空且全部檔案為 `.md`（如 `docs/*.md`、`AGENTS.md`、`README.md`），回傳 `True`。
   - `evaluate(payload, model, threshold=6, docs_only=False)`：當 `docs_only=True` 時，除 `security`（例如文件誤貼真金鑰）外，其餘 finding 一律歸入 `recorded`（保留架構建議但不擋合併，`verdict = "PASS"`）。

2. **`extract_referenced_paths(changed_files: list[str], diff: str, repo_root: Path) -> list[str]`**
   - 掃描 diff 內提及的 repo 相對路徑（如 `docs/agent-workflow-plan.md`、`.github/workflows/pr-policy.yml`），回傳「確實存在於 `repo_root` 且不在 `changed_files` 內」的去重清單。

3. **`collect_context_bundle(changed_files: list[str], diff: str, repo_root: Path, grep_runner=..., max_chars: int = 30_000, per_file_chars: int = 4_000) -> str`**
   - 0 額外 API 呼叫、純本機組裝跨檔上下文：
     1. 固定納入 `AGENTS.md`（若存在且不在 `changed_files`）。
     2. 納入 `extract_referenced_paths` 找到的參考檔。
     3. 用 `git grep -l` 找出引用到改動檔檔名（stem）的其他檔案（排除 `changed_files` 與 lockfile），最多再補 5 個檔。
     4. 每檔截斷於 `per_file_chars`，總長度上限 `max_chars`（30K 字元 ≈ 8K tokens，遠低於 250K TPM）。

4. **擴充 Schema 與 Prompt（`_REVIEW_RESPONSE_SCHEMA` + `_build_prompt`）**
   - `category` enum 從 5 類擴為 8 類：新增 `missed-update`、`scope`、`new-convention`。
   - `_build_prompt` 新增 `## 相關專案上下文（AGENTS.md 與引用檔）` 區塊，並在指令加入「反例推演」（對刪除、覆寫、權限或過濾條件主動構造 1 個正常使用卻被誤傷的反例）。

### 2. 規則文件更新（`.github/REVIEW_RULES.md`）

- 補齊 `missed-update`、`scope`、`new-convention` 定義（對齊 `claude-review.yml`）。
- 新增「純文件 PR 原則」：未改程式碼的文件／計畫 PR，架構建議最多評 3–5 分觀察、不擋合併（硬寫機密除外）。
- 新增「反例推演條款」：審查刪除、覆寫、過濾或權限條件時，強制驗證是否有正常情境會被誤傷。

### 3. 邊界條件（Edge Cases）

- `changed_files` 為空 → `is_docs_only` 回傳 `False`、`collect_context_bundle` 安全回傳 `AGENTS.md` 或空字串。
- diff 提到不存在的路徑或 `../` 越界路徑 → `extract_referenced_paths` 驗證 `resolve()` 位於 `repo_root` 內且 `is_file()` 才納入（防路徑穿越）。
- `git grep` 無任何命中（exit code 1）→ 視為空清單，不拋錯。
- 純文件 PR 誤貼真實 API Key（`category == "security"` 且 `score >= 6`）→ 即使 `docs_only=True` 仍必須 `FAIL` 阻擋。

### 4. 不在本次範圍（Out of Scope）

- 本次 PR **暫不刪除 `.github/workflows/claude-review.yml`**（依選定的階段方案 A：留著當對照組再跑 2 支 PR 確認升級有效後，下一支 PR 再移除）。
- 不導入 Flash Lite 多輪 tool-calling 迴圈（`git grep` 確定性預抓更簡單、更快、0 額外配額）。
- 不改動 `.github/workflows/gemini-review.yml` 觸發條件（只在 `actions/checkout` 確認可讀完整檔案即可；`fetch-depth: 1` 已含完整 HEAD 檔案樹供 `git grep` 使用）。

---

## Agent 自行決定

1. **上下文總上限設 30,000 字元（每檔 4,000 字元）**：目前實測 TPM 僅 15K / 250K，加上 30K 字元（約 8K tokens）仍低於上限的 10%，兼顧跨檔覆蓋率與速度。
2. **純文件 PR 的安全例外**：`docs_only=True` 只豁免非 `security` 項目，避免有人在 `.md` 裡不小心貼進密鑰卻放行。

---

## 測試範圍與目標檔案

- 測試檔案：`scripts/tests/test_gemini_review.py`
- 目標模組：`scripts/gemini_review.py`
- 規則文件：`.github/REVIEW_RULES.md`

---

## Checklist

- [x] `is_docs_only` 與 `evaluate(..., docs_only=True)`：純 `.md` PR 將非 security 問題降為 recorded（PASS），但 `security >= 6` 仍阻擋（FAIL） -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k docs_only`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 8 deselected in 0.01s
  ```
- [x] `extract_referenced_paths` 擷取 diff 提及且存在於 repo 的外部檔，忽略不存在、已在 diff 內或越界路徑 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k referenced_paths`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 9 deselected in 0.01s
  ```
- [x] `collect_context_bundle` 組合 `AGENTS.md`、參考檔與 `git grep` 引用檔，並遵守單檔與總字元上限 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k context_bundle`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 10 deselected in 0.01s
  ```
- [x] `.github/REVIEW_RULES.md` 與 `_REVIEW_RESPONSE_SCHEMA` 同步支援 8 類（含 `missed-update`、`scope`、`new-convention`）與反例推演 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k schema_categories`
  ```
  scripts/tests/test_gemini_review.py ............                         [100%]
  12 passed in 0.02s
  ```
- [x] 專案完整測試與檢查通過（`pytest`、`ruff`、`mypy`） -> verify: `cd /Users/joe/Develop/scholarship-agent/backend && uv run pytest -q ../scripts/tests tests && uv run ruff check . && uv run mypy app`
  ```
  543 passed, 1 warning in 16.07s
  All checks passed!
  Success: no issues found in 128 source files
  ```
