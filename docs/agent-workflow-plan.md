# Agent 自主工作流程計畫（Gate 1）

狀態：**已核准**（2026-11-29，使用者回覆「核准」，含「我的假設」4 條）。

## 目標

讓 agent 像員工一樣工作：開工前的方向由使用者決定（Grill me、核准計畫），之後 agent 自己做到開 PR；只有碰到「門檻」才停下來問。使用者只做三件事：核准計畫、核准 agent 自己發現的 issue、看 PR 後 merge。

先只在 scholarship-agent 試行；全域 `~/.claude/CLAUDE.md` 也一起改，因為門檻是跨專案的工作方式。

## 使用者的決定（2026-11-28 ~ 11-29）

| 題目 | 決定 |
| --- | --- |
| 授權方式 | B 分級授權：小決定 agent 自己做並記錄，門檻內的事才問 |
| 動工前要問的門檻 | 1 資料庫結構變更、2 刪除資料或改寫 git 歷史、4 對真人發出東西、5 會花錢、6 新增依賴套件、8 架構決定（新的全專案規矩，例如 `b85bc91` 一次改 7 個 feature） |
| 3 推到 main | 一律走 PR；GitHub CI 加 Claude 審查（用 Claude API key）：有沒有 bug、有沒有影響到其他地方卻沒改、有沒有照 issue 做 → 2026-12-22 改為只用 Gemini 審查，看的問題不變（ADR-167） |
| 7 公開介面改變 | 不用問；CI 失敗交回 agent 修 |
| 9 + 12 降低檢查標準 | 禁止；只有功能改變使舊檢查不適用時，在 issue 寫明哪個檢查、為什麼，審查核對 |
| 10 超出範圍 | 每個修改先有 issue（像 TDD 先紅燈）；審查核對 PR 是否照 issue |
| 11 UI 改變 | PR 時看，**必須附截圖** |
| issue 來源 | B：agent 自己發現的（bug、漏洞等）→ 開 issue、~~通知使用者、使用者加 `approved` 才動工~~ → 2026-12-17 改為「在對話問使用者，同意後把原話記在 issue、標籤換成 `from-plan` 才動工」（ADR-161）。C：使用者叫它做的 → 從核准的計畫產生 issue，計畫核准即授權 |
| 決定 1：`approved` 怎麼保證是使用者加的 | ~~A 規則禁止（CLAUDE.md + settings.json deny），接受 agent 可能繞過的風險~~ → 2026-12-17 取消 `approved` 標籤，對話同意就算授權（ADR-161，見「2026-12-17 修改」） |
| 決定 2：截圖放哪 | 截圖存本機，傳到 Claude Code session；PR 內文寫清楚「截圖在哪、怎麼看」。2026-12-22（issue #153）改為方案 A：一律用 Orca 內嵌截圖對照頁（`::orca-visual`）＋PR「## 截圖」固定三欄位；非 Orca 環境在對話貼圖並照同欄位寫 |
| 決定 3：審查何時跑 | ~~B 開 PR 與標記 ready for review 時，不是每次 push~~ → 2026-12-16 改為「測試通過且不是 draft 時自動審」（ADR-160，`docs/review-after-ci-plan.md`） |

### 我的假設（核准時一併確認）

1. 審查是**必須通過的檢查**（required check），沒過不能 merge。
2. 審查用 Sonnet（`claude-sonnet-5-5`），官方建議多數任務用 Sonnet 以控制費用；要換只改一行。
3. 通知：使用者自己到 GitHub → Settings → Notifications 打開「your own updates」email（agent 用使用者的帳號開 issue，GitHub 預設不通知自己的動作）。agent 也會在 session 裡告知。
4. API key 與花費上限由使用者自己設定（我不能代填金鑰）：在 Claude Console 建 key、設 workspace 花費上限，存成 repo secret `ANTHROPIC_API_KEY`。

## 設計

### 一個任務的完整流程

```
C：使用者 → Grill me → 計畫（docs/<x>-plan.md）核准 → 每條 checklist 開一個 issue（標 from-plan）
B：agent 發現問題 → 開 issue（標 needs-approval）→ 在對話問使用者 → 同意後記下原話、標籤換成 from-plan
                                   ↓
agent 開分支（worktree）→ TDD → 開 draft PR（內文 Closes #N）
  → CI：backend、frontend、pr-policy（不用 AI 的規則檢查）
  → 全綠 → agent 標記 ready for review → gemini-review 執行
  → 有問題 → agent 改回 draft、修正、再標 ready（最多 3 輪，之後通知使用者）
  → 全部通過 → 使用者看 PR（含截圖提示）→ 使用者 merge
```

### 元件與介面

| 元件 | 位置 | 做什麼 |
| --- | --- | --- |
| 門檻規則（跨專案） | `~/.claude/CLAUDE.md` | 列出 6 個要問的門檻、降低檢查標準的禁令、Decisions 格式只用在門檻題目、Gate 3 改成永遠走 PR、CI 失敗最多修 3 輪 |
| 專案流程 | 專案 `CLAUDE.md` | 取代「直接 commit 到 main、不開 PR」那行；寫 issue 流程（B/C、標籤）、PR 內文格式、截圖規則；沿用既有的「Claude 自行決定」段落當小決定紀錄 |
| 硬性擋住的指令 | `~/.claude/settings.json` 的 `permissions.deny` | `git push` 到 main、`gh pr merge`、加 `approved` 標籤（決定 1A：擋常見寫法，`gh api` 之類仍可能繞過；2026-12-17 起標籤停用，這條 deny 已無作用，設定檔未改） |
| 分支保護 | GitHub ruleset（main） | 只能透過 PR 合併；必須通過的檢查：`backend`、`frontend`、`pr-policy`、`gemini-review`、`ui`（2026-12-22 起，ADR-167）；不設任何人可以繞過 |
| 標籤 | GitHub labels | `needs-approval`（還沒得到同意）、`from-plan`（使用者已同意，可以動工）；`approved` 於 2026-12-17 停用 |
| issue / PR 範本 | `.github/ISSUE_TEMPLATE/task.md`、`.github/pull_request_template.md` | issue 段落：目標、驗收、需要核准的項目、檢查變更；PR 段落：Closes #N、計畫外的改動、驗證輸出、截圖 |
| 規則檢查（不用 AI） | `scripts/pr_policy.py` + `.github/workflows/pr-policy.yml` | 見下表；純函式加一層讀 GitHub 的薄包裝，純函式有 pytest 測試 |
| Gemini 審查 | `.github/workflows/ci.yml` 的 `gemini-review` 工作（2026-12-22 起是唯一的審查，ADR-167；`claude-review` 已移除） | `scripts/gemini_review.py`，準則在 `.github/REVIEW_RULES.md`；觸發：`backend`、`frontend`、`ui` 通過後，是 PR 且不是 draft 才跑；每次審查只呼叫一次 AI；必修五類 ≥ 3 分、其他類 ≥ 6 分就 FAIL，job 跟著失敗 |
| 截圖工具 | `frontend/scripts/screenshot.mjs` | 用 `playwright-core` 搭配本機已安裝的 Google Chrome（`channel: 'chrome'`），不下載瀏覽器；存到主目錄 `.screenshots/pr-<N>/`（gitignore，不會被刪 worktree 時一起刪掉） |
| 截圖對照頁 | `frontend/scripts/screenshot-gallery.mjs` | 讀主目錄 `.screenshots/pr-<N>/` 的 PNG，複製到 `ORCA_CHAT_SCRATCH_DIR` 的新檔名，產生依桌機／手機 × 淺色／深色分組的 HTML（不 base64），印出可貼的 `::orca-visual{file="..." title="PR #<N> 截圖"}`；每頁 32 張／16 MB、最多 8 頁 |

### pr-policy 規則（每條都是可測試的純函式）

| 規則 | 條件 | 不符合時 |
| --- | --- | --- |
| R1 連到 issue | PR 內文有 `Closes #N`（或 Fixes / Resolves） | 失敗 |
| R2 issue 已授權 | issue 有 `from-plan` 標籤（2026-12-17 起不再認 `approved`） | 失敗 |
| R3 門檻項目有宣告 | 改到 `backend/migrations/versions/`、`backend/uv.lock`、`frontend/package-lock.json` 時，issue 的「需要核准的項目」段落要提到 | 失敗 |
| R4 降低檢查有宣告 | diff 新增 `# type: ignore`、`# noqa`、`pytest.mark.skip`、`@ts-ignore`、`eslint-disable`，或改到 `.github/workflows/`、`pyproject.toml` 的 `[tool.ruff]` / `[tool.mypy]`、`.importlinter`、`.dependency-cruiser*` 時，issue 的「檢查變更」段落要寫理由 | 失敗 |
| R5 UI 有截圖提示 | 改到 `frontend/src/pages/`、`frontend/src/components/`、`*.css` 時，PR 內文的「## 截圖」要有固定三欄位（`在哪裡看`、`檔案位置`、`內容`）且皆有非空值，「在哪裡看」要說明 Orca 對照頁或對話貼圖（只寫 `open /path/` 不算） | 失敗 |
| R6 PR 標題格式 | PR 標題須符合「`<英文type>: <繁體中文說明>`」（可選 `(<scope>)`） | 失敗 |
| R7 計畫外的改動有同意（ADR-168） | PR 內文的「## 計畫外的改動」每項都附「使用者同意：「原句」」，且原句（至少 4 個字，空白與換行不算差異）真的在 issue 內文或 issue 留言裡，兩者都要是 repo 擁有者寫的；這一欄寫「無」或沒有這一欄時，內文其他地方不能寫「計畫外」（程式碼與註解除外）；同一個標題不能出現兩次以上 | 失敗 |

### 審查看什麼（必修五類，任何一類有真問題就擋）

1. 有沒有 bug。
2. 改了某處，呼叫它或依賴它的地方有沒有跟著改（漏改）。
3. PR 是否照 issue 做：沒有少做，也沒有多做 issue 外的事。PR 自己寫明的由 R7 擋；沒寫明的由 Gemini 列出主要改動與 issue 原句，程式核對原句是否存在（空白、換行、反引號的差異不算），找不到就記為 `scope` 觀察（只記錄、不擋，ADR-168）。
4. 測試有沒有被削弱（刪 assert、改預期值）且 issue 沒寫理由。
5. 有沒有引入新的全專案規矩（門檻 8）而 issue 沒宣告。

### PR 內文的截圖段落（R5 檢查的格式）

```markdown
## 截圖
- 在哪裡看：Orca 對照頁（回覆內 `::orca-visual`，標題「PR #<N> 截圖」）
- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-<N>/
- 內容：列表頁、詳細頁、手機寬度（375px）
```

流程：`cd frontend && node scripts/screenshot.mjs --pr <N> <網址>` → `node scripts/screenshot-gallery.mjs --pr <N>` → 回覆附上印出的 `::orca-visual{...}` → 填 PR 固定三欄位。非 Orca 環境（沒有 `ORCA_CHAT_SCRATCH_DIR`）：在對話直接貼重點截圖，`在哪裡看` 寫「對話貼圖」，其餘欄位照填。

截圖只留在本機、不進公開 repo，所以可以用本機真實資料；CI 審查看不到圖，UI 由使用者看截圖判斷。

### 邊界情況

- **PR 沒連 issue、或 issue 沒授權** → R1/R2 失敗，不能 merge。
- **review 之後又 push** → CI 重跑，測試通過後 `gemini-review` 自動重審新的 commit（ADR-160）。
- **審查 API 出錯或逾時** → 先自動換下一個 Gemini 模型，全部失敗時 `gemini-review` 失敗，擋 merge；使用者可以在 GitHub 按 re-run。
- **fork 來的 PR** → GitHub 不給 secret，審查跑不了 → 擋 merge。單人 repo，可接受。
- **agent 沒得到同意就自己換成 `from-plan`** → 規則禁止，但 CI 分辨不出來；靠 issue 裡的使用者原話事後查（ADR-161 接受的代價）。
- **審查被 PR 內容誘導（prompt injection）** → 只審同 repo 分支；Gemini 只回傳文字、沒有工具可用。
- **agent 修 3 輪仍失敗** → 停下，在 session 通知使用者並說明懷疑的原因（沿用全域規則）。
- **費用失控** → 每次審查只呼叫一次 AI、`timeout-minutes`、`concurrency: cancel-in-progress` 三層。
- **`feat/architecture-docs` 尚未合併（39 個 commit）** → 它合併後 CI 多一個 `architecture` job，要加進 required checks（checklist 最後一項）。

### 不在範圍內

- 其他專案（Usage mod 等）的 CI 與 issue 流程；試行順利後另開計畫。
- 機器人帳號（決定 1 選了 A）。
- CI 裡截圖（決定 2 選了本機）。
- auto-merge、Anthropic 代管的 Code Review 服務、看板類工具（Vibe Kanban 等）。
- 修改任何應用程式程式碼。

## 測試與驗證方式（Gate 2 怎麼套用）

| 行為 | 怎麼驗證 | 測試檔或方式 |
| --- | --- | --- |
| pr-policy R1–R7 | pytest，一條規則一組紅綠 | `scripts/tests/test_pr_policy.py` |
| CI 真的擋得住 | 開兩個測試 PR：紅＝沒連 issue 且有刻意的 bug，檢查必須失敗；綠＝正確的 PR，檢查通過 | GitHub 上的實際執行結果（`gh pr checks`） |
| 分支保護 | 試著直接 push main，必須被拒 | `git push` 的錯誤訊息 |
| 截圖工具 | 跑一次，檔案存在且 session 收到 | `ls` 與 session 畫面 |
| CLAUDE.md 規則 | 文字設定沒有單元測試；用一個試行任務走完整流程驗證 | 試行任務的 issue、PR、session 紀錄 |

## Claude 自行決定

- `scripts/pr_policy.py` 只用標準函式庫，CI 不必裝套件；另加 `added_lines()` 的測試（解析 diff 的邏輯）
- R3、R4 的「有宣告」＝段落存在且不是「無」「-」「none」；不檢查有沒有逐一點名檔案
- R4 的 pyproject.toml：只有新增含 ignore、disable_error_code、strict = false 的行才算放寬（同一檔也放套件設定）。限制：判斷時用的是整個 PR 的新增行，其他檔案剛好有 ignore 字樣時可能誤判
- R5 的「有截圖」＝「## 截圖」段落有固定三欄位（`在哪裡看`、`檔案位置`、`內容`）且非空，「在哪裡看」要含 Orca 對照頁或對話貼圖（2026-12-22 issue #153 取代原本的「提到 session 或有路徑」）
- 先 commit 一個空的 pr_policy 骨架，讓紅燈是 assertion failure 而不是 import error
- claude-review 用工作流程自己的 `github.token`，不安裝 Claude GitHub App（少一個手動步驟，也不用授權 App 的大範圍權限）
- claude-review 用結構化輸出（`--json-schema`）回傳 PASS/FAIL，留言由下一個步驟用 `gh pr comment` 貼，Claude 本身沒有寫入工具
- `anthropics/claude-code-action` 固定在 v1.0.290（`4411a9e9`，2026-11-25 發布）；`playwright-core` 用 1.65.1（2026-11-13，避開 3 天前才發布的版本）
- 截圖存主目錄 `.screenshots/`，用 `git rev-parse --git-common-dir` 找主目錄，任何 worktree 都存到同一處
- 已知限制：PR 改了 `.github/workflows/` 時，跑的是 PR 版本的審查設定，agent 理論上可以改審查讓自己通過。R4 會要求寫理由，最後一道關是使用者 merge 前看 PR
- 分支保護用 ruleset（id 28392725）：必要審核人數 0（單人開發，自己不能核准自己的 PR，把關靠 required checks 與使用者按 merge）；不要求「分支必須是最新」（否則 main 每動一次，所有 PR 都要重跑審查、多花錢）；required checks 綁 GitHub Actions（integration_id 15368），別的 App 不能冒用同名檢查；合併方式三種都允許（使用者沒要求限制）
- （2026-12-16 已由 ADR-160 解決：ready 的 PR 再推會自動重審，不必手動）已知限制（決定 3B 加上 required check 的後果，使用者 2026-11-30 設定前已知）：審查只在 ready 時跑，審查通過後再 push，新 commit 沒有 claude-review 結果，PR 會被擋。處理方式：`gh pr ready --undo` 再 `gh pr ready` 重審一次
- ADR 先不寫：專案規則要把使用者的決定追加成 ADR，但主目錄的 `docs/adr.md` 有使用者還沒提交的修改，現在改會衝突。等那些修改提交後再補

## Checklist

- [x] 使用者核准本計畫（含「我的假設」4 條） -> verify: 使用者在對話中回覆核准
  ```
  使用者（2026-11-29）：核准
  ```
- [ ] 使用者完成手動設定：GitHub「your own updates」email、Console 建 API key 與花費上限、repo secret `ANTHROPIC_API_KEY` -> verify: `gh secret list --repo JoeDunnoHowToCode/scholarship-agent` 列出 `ANTHROPIC_API_KEY`
  ```
  $ gh secret list --repo JoeDunnoHowToCode/scholarship-agent
  ANTHROPIC_API_KEY	2026-11-29T22:52:41Z
  （secret 已完成；email 通知與花費上限是使用者在網頁上設定，無法用指令確認，待使用者回覆）
  ```
- [x] 建立標籤 `needs-approval`、`approved`、`from-plan` -> verify: `gh label list | grep -E 'needs-approval|approved|from-plan'`
  ```
  needs-approval	agent 自己發現的 issue，等使用者核准	#FBCA04
  approved	使用者已核准，agent 可以動工（只有使用者能加）	#0E8A16
  from-plan	來自使用者核准過的計畫	#1D76DB
  ```
- [x] issue 範本與 PR 範本 -> verify: `ls .github/ISSUE_TEMPLATE/task.md .github/pull_request_template.md`
  ```
  .github/ISSUE_TEMPLATE/task.md
  .github/pull_request_template.md
  ```
- [x] R1：PR 內文沒有 `Closes #N` 時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r1`
  ```
  紅燈：assertion failure（commit「test: R1 ... (red)」）
  綠燈：2 passed
  ```
- [x] R2：issue 沒有 `approved` 或 `from-plan` 時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r2`
  ```
  紅燈：assertion failure（commit「test: R2 ... (red)」）
  綠燈：2 passed
  ```
- [x] R3：改到 migration 或 lockfile 而 issue 沒宣告時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r3`
  ```
  紅燈：assertion failure（commit「test: R3 ... (red)」）
  綠燈：3 passed
  ```
- [x] R4：新增 `type: ignore` 等或改到檢查設定而 issue 沒寫理由時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r4`
  ```
  紅燈：assertion failure（commit「test: R4 ... (red)」）
  綠燈：5 passed
  ```
- [x] R5：改到 UI 而 PR 沒有「## 截圖」段落時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r5`
  ```
  紅燈：assertion failure（commit「test: R5 ... (red)」）
  綠燈：4 passed
  ```
- [x] pr-policy workflow 在 PR 上執行（actions 固定 SHA） -> verify: `gh pr checks <測試 PR 編號>` 出現 `pr-policy`
  ```
  $ gh pr checks 4
  backend	pass	36s
  frontend	pass	21s
  pr-policy	pass	6s
  claude-review	skipping	0      ← draft 不跑，符合設計
  $ gh pr checks 6   # 紅色測試 PR，沒寫 Closes
  pr-policy	fail	5s
  ##[error]R1：PR 內文沒有連到 issue（要寫 Closes #編號）
  ```
- [x] claude-review workflow：draft 不跑、ready 時跑、結論 FAIL 時 job 失敗 -> verify: 紅色測試 PR 上 `gh pr checks <編號>` 顯示 `claude-review` fail，且留言指出刻意放的 bug
  ```
  紅色測試 PR #6：earliest_deadline 的 min 改成 max（現有測試仍 7 passed），內文不提示
  $ gh pr checks 6
  claude-review	fail	41s
  pr-policy	fail	5s
  backend	pass	38s
  frontend	pass	17s
  留言：- **bug** extract.py:435 earliest_deadline 的 docstring 和函式名都說要回傳最早的截止日，
        但 min 被改成 max……現有測試只有單一 scholarship 窗口，抓不到這個錯誤
        - **scope** PR 內文沒有 Closes #N……說是「整理寫法」實際改變了行為
  （#5 是同一個測試的第一版，內文寫了「刻意放了 bug」等於提示答案，取消執行並作廢）
  ```
- [x] claude-review 對正確的 PR 通過 -> verify: 綠色測試 PR 上 `gh pr checks <編號>` 全部 pass
  ```
  綠色測試 = PR #4 本身。第 1 輪 FAIL（new-convention：issue #3 沒宣告門檻 8），補寫 issue 後第 2 輪：
  $ gh pr checks 4
  backend	pass	42s
  claude-review	pass	43s
  frontend	pass	15s
  pr-policy	pass	6s
  留言：## Claude 審查：PASS ……門檻 6、門檻 8 和新增 CI 檢查，issue 都有宣告
  ```
- [x] main 分支保護（只能 PR、required checks、無人可繞過） -> verify: `gh api repos/JoeDunnoHowToCode/scholarship-agent/rulesets` 列出規則，且 `git push origin HEAD:main` 被拒
  ```
  使用者 2026-11-30 回覆「設」
  $ gh api repos/JoeDunnoHowToCode/scholarship-agent/rulesets  (POST 結果)
  {"bypass_actors":[],"enforcement":"active","id":28392725,"name":"main 保護（agent 工作流程）"}
  $ gh api repos/JoeDunnoHowToCode/scholarship-agent/rules/branches/main
  deletion
  non_fast_forward
  pull_request
  required_status_checks backend,frontend,pr-policy,claude-review
  偏離計畫：沒有實際跑 `git push origin HEAD:main`——全域 deny 規則禁止 Claude 執行這條指令（這正是設計目的），
  用 GitHub 回報「main 實際套用的規則」代替。真正的推送拒絕要等使用者或試行任務碰到時才看得到。
  ```
- [x] 截圖工具：`playwright-core` 加進 devDependencies（門檻 6，本計畫核准即授權），用本機 Chrome，存到 `.screenshots/pr-<N>/` -> verify: `cd frontend && node scripts/screenshot.mjs --pr 0 http://127.0.0.1:5173/ && ls /Users/joe/Develop/scholarship-agent/.screenshots/pr-0/`
  ```
  （實際用 port 5199 的臨時 dev server；vite 只綁 localhost，所以用 localhost 不用 127.0.0.1）
  $ node scripts/screenshot.mjs --pr 0 http://localhost:5199/
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-0/home-desktop.png
  /Users/joe/Develop/scholarship-agent/.screenshots/pr-0/home-mobile.png
  手機寬度那張已用 SendUserFile 傳到 session，使用者那邊顯示成功（1 file delivered to user）
  ```
- [x] `.gitignore` 加 `.screenshots/` -> verify: `git check-ignore .screenshots/x.png`
  ```
  .screenshots/x.png
  ```
- [x] 專案 `CLAUDE.md`：取代「直接 commit 到 main」那行，加入 issue 流程、PR 格式、截圖規則 -> verify: `grep -n '不開 PR' CLAUDE.md` 沒有結果，且 `grep -n 'from-plan' CLAUDE.md` 有結果
  ```
  $ grep -n '不開 PR' CLAUDE.md
  （沒有結果）
  $ grep -n 'from-plan' CLAUDE.md
  23:  - 使用者叫你做的：從使用者核准的計畫，每條 checklist 開一個 issue，標 `from-plan`
  ```
- [x] 全域 `~/.claude/CLAUDE.md`：門檻清單、降低檢查禁令、Decisions 只用於門檻、Gate 3 永遠走 PR（改前改後對照貼給使用者看） -> verify: `diff` 改前備份與改後檔案
  ```
  $ diff ~/.claude/CLAUDE.md.bak-2026-11-29 ~/.claude/CLAUDE.md
  71c71：Decisions 開頭加上「只有門檻題目要我選，其他自己決定並記錄」
  86a87,105：新增 # Autonomy thresholds（門檻 1、2、4、5、6、8；其他自己決定並記錄；不准降低檢查；UI 截圖）
  127a147,148：Gate 3 加「不推 main、不 merge」「CI 或審查失敗修 3 輪後停下」
  （完整 diff 已貼給使用者；備份在 ~/.claude/CLAUDE.md.bak-2026-11-29）
  ```
- [x] 全域 `~/.claude/settings.json`：deny `git push` 到 main、`gh pr merge`、加 `approved` 標籤 -> verify: 在新 session 請 agent 執行 `gh pr merge 1`，被權限擋下
  ```
  （偏離計畫：沒開新 session，直接在本 session 測；設定已即時生效）
  $ gh pr merge 999999 --repo JoeDunnoHowToCode/this-repo-does-not-exist
  Permission to use Bash with command gh pr merge 999999 ... has been denied.
  備份在 ~/.claude/settings.json.bak-2026-11-29
  ```
- [ ] 試行任務：挑一個小 issue 走完整流程（issue → PR → CI → 審查 → 使用者 merge） -> verify: `gh pr view <編號> --json state,mergedBy` 顯示 MERGED 且由使用者 merge
- [x] 完整測試：`cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`；`cd frontend && npm run build` -> verify: 貼出輸出
  ```
  backend：482 passed, 1 warning；ruff All checks passed!；mypy Success: no issues found in 126 source files
  frontend：npm run build ✓ built in 484ms
  scripts/tests：17 passed
  ```
- [x] ~~`feat/architecture-docs` 合併後，把 `architecture` 加進 required checks~~ **不適用（2026-12-12）**：PR #2 已關閉，改由 PR #10（ADR-144）取代且不加 CI 檢查，無需修改 ruleset

## 2026-12-17 修改：拿掉 `approved` 標籤（issue #81，ADR-161）

上面 checklist 裡提到 `approved` 的已打勾項目是當時的驗證紀錄，保留原樣；現行規則以這一段為準。

### 設計

- 授權：使用者 2026-12-17 在對話裡決定，原話記在 issue #81。
- 標籤只剩兩個：`needs-approval`（agent 自己發現、還沒得到同意）、`from-plan`（使用者已同意，可以動工）。
- 狀態變化：`needs-approval` → 在對話問 → 使用者同意 → 原話記在 issue、標籤換成 `from-plan` → 動工。沒同意就停在 `needs-approval`，不動工、不換標籤。
- 介面：`scripts/pr_policy.py` 的 R2 只認 `from-plan`。例：`["from-plan"]` 通過；`["approved"]`、`["needs-approval"]` 失敗；`["approved", "from-plan"]` 通過（舊 issue 不受影響）。
- 不在範圍：資料庫來源狀態 `sources.status` 的 `approved`；刪除 GitHub 上的 `approved` 標籤（合併後另外做）；`~/.claude/settings.json`。

### Checklist

- [x] R2：issue 只有 `approved` 標籤時判定失敗 -> verify: `cd backend && uv run pytest ../scripts/tests/test_pr_policy.py -q -k r2`
  ```
  紅燈（commit eae55f9）：AssertionError: assert False …… 1 failed, 2 passed, 20 deselected
  綠燈（commit feaa933）：3 passed, 20 deselected in 0.01s
  ```
- [x] 既有測試的「已授權」假資料改成 `from-plan`，其他斷言不動 -> verify: `cd backend && uv run pytest ../scripts/tests -q`
  ```
  47 passed in 7.14s
  （CI 沒有跑 scripts/tests，這是本機的結果）
  ```
- [x] 現行規則、範本與程式不再提到 `approved` -> verify: `grep -rn approved AGENTS.md .github scripts/pr_policy.py`
  ```
  （沒有結果）
  ```
- [x] 後端檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```
  536 passed, 2 warnings in 18.33s
  All checks passed!
  Success: no issues found in 139 source files
  ```
