# 審查接在測試之後自動執行（計畫）

狀態：**使用者 2026-12-16 核准，已實作並驗證，等合併**（issue #58，PR #59，ADR-160）。2026-12-22 補上「審查被誤略過」的漏洞，見第 11 節（issue #144）。同日起審查只剩 `gemini-review`，`claude-review` 已移除（ADR-167，issue #156）；觸發規則不變，以下提到「兩個審查」的是當時的紀錄。

Track：Everything else（Gates 1–3）。

## 1. 目標

合併進 `main` 的 commit 一定被審查過，而且這件事由 GitHub 執行，不靠人記得下指令。

三條固定規則：

| 情況 | 結果 |
| --- | --- |
| PR 是 draft | 只跑測試，不審查、不花 AI 費用 |
| PR 是 ready，測試沒過 | 不審查、不花 AI 費用 |
| PR 是 ready，測試通過 | 審查一次；之後每次推上去且測試通過，再審一次 |

## 2. 為什麼要改

現況（`docs/agent-workflow-plan.md` 決定 3B，2026-11-30）：審查只在「開 PR、draft 轉 ready、重新開啟」時跑。

兩個問題：

1. 審查通過後再推 commit，新 commit 沒有 `claude-review` 結果，而它是必要檢查，PR 會被擋。解法是手動 `gh pr ready --undo` 再 `gh pr ready`。2026-12-16 的 PR #53 就是漏了這一步而卡住。
2. 測試還沒過時轉 ready，審查照樣會跑。「CI 全綠才 ready」只是文字規則，系統不擋。

## 3. 使用者的決定（2026-12-16）

- 觸發方式：改成「測試通過後自動審查」（取代決定 3B）。
- Claude 與 Gemini 兩個審查都跟著每次重審。

## 4. 設計

### 做法

把兩個審查從各自的工作流程檔，搬進 `ci.yml` 成為兩個工作（job），用 `needs` 指定要等測試的工作通過。

```
改之前：三個互不相關的工作流程
  ci.yml             backend, frontend（PR #56 合併後多一個 ui）
  claude-review.yml  轉 ready 時跑
  gemini-review.yml  轉 ready 時跑

改之後：一個工作流程，有先後
  backend ─┐
  frontend ─┼─ 全部通過 且 是 PR 且 不是 draft ─→ claude-review、gemini-review
  ui ───────┘
```

名詞：

- `needs`：GitHub Actions 的設定，表示「這個工作要等列出的工作都成功才開始」；有一個失敗，這個工作就被略過。
- `synchronize`：推新 commit 到 PR 時 GitHub 發出的事件。`pull_request` 沒寫 `types` 時，預設就包含 `opened`、`synchronize`、`reopened`（GitHub 官方文件）。

### 要改的檔案

| 檔案 | 改動 |
| --- | --- |
| `.github/workflows/ci.yml` | `pull_request` 加上 `types: [opened, synchronize, reopened, ready_for_review]`（多了轉 ready 時也跑）；新增 `claude-review`、`gemini-review` 兩個工作，內容從原檔搬過來，加上 `needs` 與 `if`；兩個工作各自宣告要用的權限；加 `concurrency`，同一個 PR 有新的執行時取消舊的 |
| `.github/workflows/claude-review.yml` | 刪除（內容搬進 `ci.yml`） |
| `.github/workflows/gemini-review.yml` | 刪除（內容搬進 `ci.yml`） |
| `AGENTS.md` | PR 流程那一行改成新流程 |
| `docs/agent-workflow-plan.md` | 決定 3 與「已知限制」兩處註明已由本計畫取代 |
| `docs/adr.md` | 新增一筆 ADR（編號接在當時最後一筆之後） |
| `docs/progress.md` | 記一行 |

審查的提示詞、模型、`--max-turns`、門檻分數、`scripts/gemini_review.py` 都不改。

### 檢查名稱

`main` 的分支規則要求 `backend`、`frontend`、`pr-policy`、`claude-review` 四個檢查。檢查名稱來自工作的名稱，所以搬進 `ci.yml` 後工作仍叫 `claude-review`，分支規則不用改。這一點要在 PR 上實際確認（見第 6 節）。

### 邊界情況

- **推到 `main`（合併後）**：`ci.yml` 也在這時候跑。審查工作用 `if: github.event_name == 'pull_request'` 排除，不會審。
- **CI 跑到一半才改草稿狀態**：以測試跑完當下的狀態為準（`draft-state` 工作即時查詢），不看觸發當下的狀態（第 11 節）。
- **連續快速推兩次**：`concurrency` 取消舊的那一次。舊的如果已經進到審查，已花的費用不退。
- **轉 ready**：整個 CI 重跑一次（約 1–2 分鐘），通過後才審。
- **改 PR 內文**：不觸發 CI，也不觸發審查（`edited` 不在清單裡）。
- **測試失敗**：審查工作顯示為「略過」。GitHub 把略過的必要檢查當成通過，但 `backend`、`frontend` 本身是必要檢查，所以 PR 仍然被擋。
- **想連推好幾個 commit 只審一次**：先 `gh pr ready --undo`，推完再 `gh pr ready`。這是可選的省錢手段，不再是必要步驟。

## 5. 這次不做

- 不把 `pr-policy` 設成審查的前置條件。它在改 PR 內文時也會跑，併進來會讓「改內文」觸發審查。後果：`pr-policy` 沒過時審查仍可能執行。
- 不改分支規則（不把 `ui`、`gemini-review` 加成必要檢查）。那是你的設定，要改請另外決定。
- 不改審查的內容、模型或門檻。
- 不加「每個 PR 最多審幾次」的程式上限。「最多修 3 輪」仍是給 agent 的行為規則。

## 6. 要驗證的行為

工作流程檔是設定，不是程式，沒辦法在本機先寫一個失敗的測試。這裡的「紅燈」是在這個 PR 上實際觀察 GitHub 的行為（PR 用的是它自己改過的 `ci.yml`，所以可以自我驗證）。每一項都貼 `gh` 指令的輸出。

- [x] draft 時推 commit：測試會跑，兩個審查都是略過 -> verify: `gh pr checks <PR>`（`claude-review`、`gemini-review` 為 skipping）
  ```
  commit 6adf414，PR #59 為 draft：
  backend: success / frontend: success / ui: success
  claude-review: skipped / gemini-review: skipped
  ```
- [x] ready 且測試失敗：兩個審查都是略過 -> verify: 推一個故意讓前端測試失敗的 commit，`gh pr checks <PR>`；確認後用新的 commit 還原（不改寫歷史）
  ```
  commit d7db3fe（故意失敗的測試），PR 已轉 ready：
  frontend: failure / backend: success / ui: success
  claude-review: skipped / gemini-review: skipped
  PR 留言數 0。下一個 commit 1bafc03 已刪掉那個測試，frontend/ 與 main 沒有差異。
  ```
- [x] ready 且測試通過：兩個審查都執行，並在 PR 留言 -> verify: `gh pr checks <PR>` 與 `gh pr view <PR> --json comments`
  ```
  commit 1bafc03：三個測試工作 06:28:59 開始，兩個審查 06:30:04 才開始
  gemini-review: success / claude-review: success
  PR 留言：「Claude 審查：PASS」（06:30:52）、「Gemini 審查：PASS」（06:31:00）
  ```
- [x] ready 狀態下再推一個 commit：不用手動操作，兩個審查對新 commit 重跑 -> verify: `gh run list --branch <分支>` 顯示新 commit 有審查紀錄
  ```
  1bafc03 就是在 ready 狀態下直接 git push 的，沒有執行 gh pr ready --undo 或 gh pr ready；
  同一次執行裡兩個審查都跑了（見上一項）。
  ```
- [x] 檢查名稱仍是 `claude-review`，PR 的合併狀態是 `CLEAN` -> verify: `gh pr view <PR> --json mergeStateStatus`
  ```
  gh pr checks 59 列出的名稱：claude-review、gemini-review、backend、frontend、pr-policy、ui
  gh pr view 59 --json mergeStateStatus → CLEAN
  ```
- [ ] 推到 `main` 時不審查 -> verify: 讀 `ci.yml` 的 `if` 條件；合併後 `gh run list --branch main --limit 1` 的審查工作為略過
  ```
  只完成一半：ci.yml 兩個審查工作的 if 都是
  github.event_name == 'pull_request' && github.event.pull_request.draft == false
  合併後的那一次執行還沒發生，所以沒有勾。合併後用 gh run list --branch main --limit 1 確認。
  ```
- [x] 既有檢查沒有被放寬 -> verify: `git diff origin/main -- .github/workflows/ci.yml` 中 `backend`、`frontend` 的步驟沒有刪減
  ```
  git diff origin/main -- .github/workflows/ci.yml 被刪掉的行只有一行註解改寫：
  -  contents: read  # 只需要讀程式碼
  backend、frontend、ui 三個工作的步驟沒有任何刪減。
  ```
- [x] 後端完整測試 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```
  沒有在本機跑（這個 worktree 沒有 backend/.env），以下是 CI 在 1bafc03 的輸出：
  513 passed, 2 warnings in 4.91s
  All checks passed!
  Success: no issues found in 135 source files
  ```

驗證過程預計會呼叫審查 2–3 次（第三、四項各一次，可能加一次修正）。實際：這份驗證結果推上去之前呼叫了 1 次（Claude 與 Gemini 各一），推上去後會再自動審 1 次。

## 7. 需要核准的項目

- 門檻 5（費用）：ready 之後每次推上去且測試通過，就多一次 Claude 與一次 Gemini 審查。
- 門檻 8（全專案規矩）：審查的觸發方式改變，取代決定 3B。
- 檢查變更：刪除兩個工作流程檔，內容原樣搬進 `ci.yml`，沒有放寬或略過任何檢查。

## 8. 相依

- 最好等 PR #56 合併後再開始，`needs` 才能包含 `ui`。如果先做這個，`needs` 先寫 `backend`、`frontend`，#56 合併時再補上 `ui`。
- ADR 編號要看 PR #53 是否已合併（#53 用到 ADR-159）。

## 9. Claude 自行決定

1. 用「搬進 `ci.yml` 加 `needs`」，不用 `workflow_run`（一個工作流程跑完啟動另一個）。原因：官方文件寫 `workflow_run` 的執行掛在預設分支的最新 commit 上；我推論審查結果不會出現在 PR 上，必要檢查無法滿足。這個推論沒有實測過。
2. 兩個審查是兩個獨立的工作，不合成一個。原因：分支規則認的是 `claude-review` 這個名稱；一個失敗不該讓另一個不跑。
3. 不把 `pr-policy` 當前置條件（理由見第 5 節）。

## 10. 還沒查證

- 搬進 `ci.yml` 後檢查名稱是否維持 `claude-review`（第 6 節會驗證）。
- 每次審查的實際金額：我沒有數字，要看 Claude Console 與 Gemini 的用量紀錄。
- `claude-code-action` 在 `synchronize` 事件下的行為是否和 `ready_for_review` 相同（第 6 節第四項會驗證）。

## 11. 修正：審查被略過卻算通過（2026-12-22，issue #144）

**發生什麼事**：PR #142 連續執行 `gh pr ready --undo` → push → `gh pr ready`，commit `7d97d07` 只有一次 CI（run 50965084483），兩個審查都是 skipped。`claude-review` 是必過檢查，GitHub 把 skipped 當成通過，所以沒審過也能合併。

**原因**：審查的 `if` 看 `github.event.pull_request.draft`，那是事件觸發當下的狀態，不是審查要開始時的狀態。

**改法**：

```
backend、frontend、ui 都通過
  → draft-state：gh pr view --json isDraft 查即時狀態
  → claude-review、gemini-review：明確查到是草稿才略過，其他都審
```

| 情況 | 審查 |
| --- | --- |
| 觸發時是草稿，測試跑完前改成可審查 | 會審（修正前：略過） |
| 查不到草稿狀態，或 `draft-state` 自己失敗 | 會審 |
| 測試跑完時是草稿、測試沒過、推到 `main` | 不審（不變） |

審查的 `if` 逐一寫明三個測試工作要成功，並加上 `!cancelled()`。只寫 `needs` 的話，`draft-state` 失敗會連帶略過審查，漏洞會換個地方出現。

驗證：`cd backend && uv run pytest -q ../scripts/tests/test_ci_review_conditions.py`（在本機模擬 GitHub 依 `needs` 與 `if` 決定工作跑不跑）。在 GitHub 上的實測結果寫在 PR。

- [x] 草稿 PR 只跑測試，不審查 -> verify: `gh run view 50975919053 --json jobs`
  ```
  PR #147 為 draft：backend / frontend / ui / draft-state: success
  claude-review: skipped / gemini-review: skipped
  ```
- [x] 觸發時是草稿、測試跑完前改成可審查，審查會執行 -> verify: `gh run view 50976395165 --json jobs`
  ```
  改回草稿 → push e06612d → 馬上改成可審查，兩次 CI 中留下 push 那一次（重跑沿用原事件）：
  backend / frontend / ui / draft-state: success
  claude-review、gemini-review 都有執行，不是 skipped
  ```
