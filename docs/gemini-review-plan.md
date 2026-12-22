# Gemini PR 審查與自動合併驗證計畫（階段 1：`scholarship-agent`）

> 現況（2026-12-22，ADR-167，issue #156）：Gemini 是唯一的 PR 審查，`gemini-review` 是必過檢查，`claude-review` 已移除。必修五類（`scope`、`missed-update`、`new-convention`、`correctness`、`weakened-test`）≥ 3 分就擋，其他類 ≥ 6 分才擋。最新準則看 `.github/REVIEW_RULES.md`；以下是當時的計畫紀錄。

## 背景與現況（實查結果）

- Repo：`JoeDunnoHowToCode/scholarship-agent`（`public`）
- 既有 CI 與保護機制：
  - `.github/workflows/ci.yml`：backend（`pytest`、`ruff`、`mypy`）+ frontend（`npm run build`）
  - `.github/workflows/pr-policy.yml` + `scripts/pr_policy.py`：純 Python 檢查 R1–R5（連到 issue、`approved`/`from-plan`、門檻宣告、檢查變更理由、UI 截圖提示）
  - `.github/workflows/claude-review.yml`：目前用 `ANTHROPIC_API_KEY` 跑 Claude 審查
  - `.githooks/pre-commit`（`core.hooksPath=.githooks`）：`gitleaks` 掃描金鑰
  - Ruleset：`main 保護（agent 工作流程）`
- 經 Google `/v1beta/models` 實查確認的模型 ID（皆為 Free Tier 可用配額，依強到弱自動 fallback）：
  1. `gemini-4-hydrogen`（5 RPM / 20 RPD）
  2. `gemini-3.8-flash`（5 RPM / 20 RPD）
  3. `gemini-3.6-flash`（5 RPM / 20 RPD）
  4. `gemini-3-flash-preview`（5 RPM / 20 RPD）
  5. `gemini-3.5-flash-lite`（15 RPM / 500 RPD，保底）
- 尚未設定：
  - GitHub Secret 目前只有 `ANTHROPIC_API_KEY`，需由使用者補上 `GEMINI_API_KEY`
  - Repo 設定 `allow_auto_merge: false`、`delete_branch_on_merge: false`

---

## 設計草圖（Design Sketch）

### 1. 檔案與介面

1. **`.github/REVIEW_RULES.md`**（審查準則，之後可直接整包搬進 `<username>/.github`）
   - 定義 `風險分數 = impact (1..3) × likelihood (1..3)`
   - **阻擋門檻**：`score >= 6`（P0 Critical）→ `FAIL`（觸發修正迴圈，最多 3 輪）
   - **只記錄不擋**：`3 <= score <= 5`（P1 Record）→ 列在留言的「觀察紀錄（不擋合併）」
   - **忽略不輸出**：`score <= 2`（P2 Nit）→ 過濾不洗版
   - 五大 Critical 類別：`security`、`data-integrity`、`correctness`、`breaking-change`、`verification-gap`
   - 防鑽牛角尖條款：只審本次 PR diff、禁止脫離專案規模的極端假設、不重複念 lint/排版

2. **`scripts/gemini_review.py`**（純 Python 標準函式庫 `urllib.request`，零新增依賴，對齊 `scripts/pr_policy.py` 風格）
   - 資料模型：
     - `Finding(category, file, line, impact, likelihood, detail, suggestion)`，由 Python 計算 `score = impact * likelihood`（不信任模型口算）
     - `ReviewResult(summary, blocking: list[Finding], recorded: list[Finding], ignored_count: int, verdict: Literal["PASS", "FAIL"], model: str)`
   - 核心純函式（皆可單元測試）：
     - `filter_diff(raw_diff: str, max_chars: int = 120_000) -> str`：排除 lockfile（`uv.lock`、`package-lock.json` 等）與超長單檔 diff 截斷，避免撞 `250K TPM`
     - `extract_json(raw: str) -> dict`：支援純 JSON 或 Markdown ```` ```json ... ``` ```` 區塊；解析失敗丟 `ValueError`
     - `evaluate(payload: dict, model: str, threshold: int = 6) -> ReviewResult`：驗證 `impact`/`likelihood` 在 `1..3` 範圍、分類 `blocking` / `recorded` / `ignored`、`verdict = "FAIL" if blocking else "PASS"`
     - `format_comment(result: ReviewResult, threshold: int = 6) -> str`：輸出繁體中文 PR 留言（標題含 PASS/FAIL、使用模型、摘要、Blocking 清單、Record 清單）
     - `call_with_fallback(prompt: str, api_key: str, models: tuple[str, ...], caller=...) -> tuple[str, dict]`：依序呼叫 Gemini REST API（含 `responseMimeType: "application/json"`），遇 HTTP `429` / `404` / `503` 自動切換下一個模型；全部失敗丟 `RuntimeError`
   - CLI 進入點 `main()`：
     - 透過 `gh` 讀取 PR 內文、對應 issue 與 diff，呼叫 `filter_diff` → 組合 `.github/REVIEW_RULES.md` 與 prompt → `call_with_fallback` → `evaluate` → `format_comment` 寫入 `review.md` 並貼上 PR 留言
     - `verdict == "PASS"` 回傳 exit 0，否則回傳 exit 1

3. **`.github/workflows/gemini-review.yml`**
   - 觸發時機：`pull_request`（`opened`, `ready_for_review`, `reopened`），`draft == false` 才跑（與既有 `claude-review.yml` 一致）
   - 單次 API 呼叫（1 PR = 1 request，不裝 `run-gemini-cli`，省去 npm 安裝時間並避開多輪請求燒爆 20 RPD）
   - `actions/checkout` 固定到與專案一致的 commit SHA（`3d3c42e5aac5ba805825da76410c181273ba90b1`）
   - 傳入 `GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}` 與 `GH_TOKEN: ${{ github.token }}`
   - 若 diff 改到 `frontend/src/pages/`、`frontend/src/components/` 或 `*.css`，自動幫 PR 加上 `needs-human-ui` 標籤（提醒人工看截圖）

4. **`.github/pull_request_template.md`**（微調，完全相容 `scripts/pr_policy.py`）
   - 保留 `Closes #`、`## 做了什麼`、`## 驗證`、`## 截圖`（不破壞 R1 與 R5）
   - 在 `## 做了什麼` 註解補上「原本是什麼 → 改完結果與影響」提示

### 2. 邊界條件（Edge Cases）

- Diff 包含 `uv.lock`、`package-lock.json` 或超大自動產生檔 → `filter_diff` 跳過 lockfile 並截斷超長 diff，不撞 250K TPM
- 第 1 順位模型回傳 HTTP `429`（額度滿）、`404`（模型下架）或 `503`（暫時故障）→ `call_with_fallback` 自動跳下一個模型；若全部失敗則印 `::error::` 並回傳 exit 1（fail-closed）
- `GEMINI_API_KEY` 未設定 → 立即印清楚錯誤訊息並回傳 exit 1
- Gemini 回傳文字包在 ```` ```json ```` code fence 內 → `extract_json` 正常解析
- `impact` 或 `likelihood` 超出 `1..3` 或非整數 → 拋出 `ValueError`（fail-closed）
- `findings` 為空或只有 3–5 分的觀察項目 → `verdict = "PASS"`，留言照常列出觀察紀錄
- PR 修改 `.github/workflows/` 會觸發既有 `pr-policy.py` R4 → 本次 PR 對應的 issue 必須填寫「檢查變更」理由

### 3. 不在本次範圍（Out of Scope）

- 不刪除既有的 `.github/workflows/claude-review.yml`（先並存跑 2–3 個 PR 實測對照，確認 Gemini 品質穩定後再移除並更新 Ruleset）
- 不在本階段建立 `<username>/.github` 雲端 Global repo（等階段 1 驗證完再搬）
- 不在本階段修改 `~/.gemini/config/GEMINI.md` 或開啟 repo `allow_auto_merge`（等實測確認無誤判再開）
- 不在本階段新增 `.githooks/post-merge` worktree 清理 hook（另案處理）

---

## Agent 自行決定

1. **先讓 `gemini-review.yml` 與 `claude-review.yml` 並存**：不影響既有 `main 保護` Ruleset，且可在同一支測試 PR 直接比較 Gemini 與 Claude 的審查差異。
2. **改用單次 REST API（純 Python 標準函式庫）取代 `run-gemini-cli`**：1 PR 只花 1 次 request，讓 `gemini-4-hydrogen` / `3.8` / `3.6` / `3-flash-preview` 合計 80 RPD 都能穩定當主力，且零新增依賴。
3. **不先做「簡單 PR 丟 Lite」分級路由**：80 RPD 非 Lite 免費額度已夠個人開發，避免按行數誤把「短但致命」的改動分給 Lite。

---

## 測試範圍與目標檔案

- 測試檔案：`scripts/tests/test_gemini_review.py`（對齊既有 `scripts/tests/test_pr_policy.py` 慣例）
- 目標模組：`scripts/gemini_review.py`
- Workflow 語法檢查：YAML 解析檢查 + 完整後端檢查（`pytest`、`ruff`、`mypy`）

---

## Checklist

- [x] `filter_diff` 排除 lockfile 並在超過 `max_chars` 時截斷 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k filter_diff`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed in 0.01s
  ```
- [x] `extract_json` 可解析純 JSON 與 markdown json code fence，無效文字拋出 ValueError -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k extract_json`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 1 deselected in 0.01s
  ```
- [x] `evaluate` 依 `impact * likelihood` 分類：`>= 6` 歸 blocking（FAIL）、`3..5` 歸 recorded（PASS）、`<= 2` 歸 ignored（PASS），並拒絕超出 `1..3` 範圍的分數 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k evaluate`
  ```
  scripts/tests/test_gemini_review.py ..                                   [100%]
  2 passed, 2 deselected in 0.02s
  ```
- [x] `format_comment` 輸出繁體中文 Markdown（含 verdict、模型名稱、summary、blocking 與 recorded，不含 ignored） -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k format_comment`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 4 deselected in 0.01s
  ```
- [x] `call_with_fallback` 在 429 / 404 / 503 時自動切換下一個模型，全部失敗時拋出 RuntimeError -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/pytest scripts/tests/test_gemini_review.py -k fallback`
  ```
  scripts/tests/test_gemini_review.py .                                    [100%]
  1 passed, 5 deselected in 0.01s
  ```
- [x] `.github/REVIEW_RULES.md`、`.github/pull_request_template.md` 與 `.github/workflows/gemini-review.yml` 建立完成且 YAML 格式有效 -> verify: `cd /Users/joe/Develop/scholarship-agent && backend/.venv/bin/python -c "import yaml; yaml.safe_load(open('.github/workflows/gemini-review.yml'))"`
  ```
  YAML OK: ['gemini-review']
  ```
- [x] 專案完整後端與腳本檢查通過（不破壞既有測試與規則） -> verify: `cd /Users/joe/Develop/scholarship-agent/backend && uv run pytest -q ../scripts/tests tests && uv run ruff check . && uv run mypy app`
  ```
  514 passed, 1 warning in 23.11s
  All checks passed!
  Success: no issues found in 128 source files
  ```
