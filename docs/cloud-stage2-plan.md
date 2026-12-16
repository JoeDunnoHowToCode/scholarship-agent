# 階段 2 細部計畫：快照改走 SnapshotStore 插座並上傳 GCS（Gate 1）

狀態：**已核准**（2026-12-16，使用者於 Gate 1 核准）｜Issue #51｜上層計畫：`docs/cloud-deploy-plan.md` 階段 2、ADR-155

軌道：一般功能（Gate 1–3）。基準：`origin/main` = `a7a633d`，完整測試 513 passed（在拋棄式資料庫實跑）。

## 一、現況（2026-12-16 實測）

| 項目 | 實際狀況 |
| --- | --- |
| 進度 | 尚未開始：沒有 storage 程式、分支或 PR |
| 快照檔案 | 5,993 個、995.6 MB（上層計畫寫的 5,694 個已過時，而且每天會增加） |
| 資料庫與檔案 | `snapshots` 4,944 筆，檔案全部都在，路徑全是相對路徑 |
| 孤兒檔案 | 1,033 個原始檔（160.8 MB）沒有資料庫紀錄 |
| 直接讀寫快照的模組 | 7 支，和 Issue 列的一致 |
| 這 7 支的測試 | `transcribe`、`pieces_of`、`pdf_links`、`import_programmes`、`replay` 目前沒有直接的測試 |
| GCP | `gcloud` 已安裝並登入 1 個帳號；沒有預設專案，也沒有程式用的登入憑證（ADC） |

## 二、上層計畫沒寫到、實測發現的問題

1. **路徑防護會讓 36 個既有測試失敗**（10 個檔案）：測試把暫存檔的絕對路徑寫進 `file_path`，被視為跑出快照資料夾。
   - 做法：新增 `backend/tests/conftest.py`，測試時自動把 `SNAPSHOT_DIR` 指到 `tmp_path`。實測 513 passed，既有測試不用改，防護也不用放寬。
   - 附帶好處：測試不會寫進真的快照資料夾。
2. **`google-cloud-storage` 過不了 strict mypy**（沒有 `py.typed`）。加註解略過型別檢查，或在 `pyproject.toml` 放寬，都會觸發 `pr-policy` R4。
   - 做法：`gcs.py` 用 `import_module` 載入，實測 mypy 通過，檢查不用放寬。
   - 附帶好處：只有設成 `gcs` 時才載入，本機 worker 在安裝新套件前也能照常執行。
3. **新增 1 個套件，實際會多裝 8 個**：`google-cloud-storage`、`google-cloud-core`、`google-api-core`、`google-resumable-media`、`google-crc32c`、`googleapis-common-protos`、`proto-plus`、`protobuf`。

## 三、設計

```text
fetch / catalogue / extract / pdfs / index / replay
        -> snapshot_store()            （features/sources/fetch.py，依設定選一個）
             -> LocalSnapshotStore     （預設，backend/data/snapshots/）
             -> GcsSnapshotStore       （snapshot_backend=gcs）
transcribe(reader, store, key)         （由呼叫的人把 store 傳進來）
```

介面（`backend/app/core/storage/base.py`）：

```python
class SnapshotStore(Protocol):
    def read_bytes(self, key: str) -> bytes: ...   # 沒有這個檔：FileNotFoundError
    def write_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None: ...
    def exists(self, key: str) -> bool: ...
```

- `key` 就是 `snapshots.file_path`，例如 `89/20261107T031500Z_ab12cd34ef56.html`；資料表不變。
- 設定新增 `snapshot_backend`（預設 `local`）、`gcs_snapshot_bucket`、`gcs_snapshot_prefix`。

邊界情況：

| 情況 | 結果 |
| --- | --- |
| `../../.env` 或資料夾外的絕對路徑 | `ValueError`，不讀寫 |
| 檔案不存在（兩種 store） | `FileNotFoundError` |
| `snapshot_backend=gcs` 但沒設 bucket | 立刻報錯並說明缺哪個設定，不退回本機 |
| 已有轉錄稿 `.transcribe-1.json` | 直接使用，不呼叫 AI |
| 上傳時遠端已有同名檔、內容不同 | 不覆蓋，列出來並以失敗結束 |

不在範圍：

- 切換本機 worker 到 GCS（仍用 `local`）。
- GCS 暫時性錯誤在背景工作裡的重試分類：階段 4 做雲端工作時一起處理。
- 清理孤兒檔案，以及修正它的成因（抓取失敗、資料庫復原後，檔案仍留在磁碟）。
- 資料庫遷移、Cloud SQL、Vercel。

## 四、測試哪些行為

| 測試檔 | 對象 | 行為 |
| --- | --- | --- |
| `tests/test_storage.py` | `core/storage/local.py` | 寫入後讀得回來；缺檔報錯；擋路徑穿越 |
| `tests/test_storage.py` | `core/storage/gcs.py` | 加上 prefix 讀寫；缺檔轉成 `FileNotFoundError`（只假造 GCS 這個外部邊界） |
| `tests/test_storage.py` | `sources/fetch.py` | `snapshot_store()` 依設定選擇；缺 bucket 報錯 |
| `tests/test_snapshot_modules_db.py` | 7 支模組 | 檔案只放在假的 GCS、不放本機，各模組仍能讀寫；有轉錄稿就不呼叫 AI |
| `tests/test_sync_snapshots.py` | `scripts/sync_snapshots.py` | 只上傳缺少的；內容不同時不覆蓋且失敗；`--verify` 抓得出缺檔 |

## 五、執行清單

- [x] 新增 `google-cloud-storage` 與 `tests/conftest.py`，既有測試不變 -> verify: `cd backend && uv run pytest -q && uv run mypy app`
  ```text
  536 passed, 2 warnings in 2.71s
  Success: no issues found in 139 source files
  ```
- [x] `LocalSnapshotStore`（含路徑防護） -> verify: `cd backend && uv run pytest tests/test_storage.py -k local`
  ```text
  ======================= 6 passed, 5 deselected in 0.12s ========================
  ```
- [x] `GcsSnapshotStore` -> verify: `cd backend && uv run pytest tests/test_storage.py -k gcs`
  ```text
  ======================= 4 passed, 7 deselected in 0.11s ========================
  ```
- [x] 三個設定與 `snapshot_store()` -> verify: `cd backend && uv run pytest tests/test_storage.py -k factory`
  ```text
  ======================= 3 passed, 8 deselected in 0.11s ========================
  ```
- [x] `fetch.py` 寫入、`catalogue.py` 讀取改走插座 -> verify: `cd backend && uv run pytest tests/test_snapshot_modules_db.py -k "fetch or catalogue"`
  ```text
  ======================= 2 passed, 7 deselected in 0.25s ========================
  ```
- [x] `transcribe.py` 的 PDF 與轉錄稿改走插座 -> verify: `cd backend && uv run pytest tests/test_snapshot_modules_db.py -k transcribe`
  ```text
  ======================= 1 passed, 8 deselected in 0.24s ========================
  ```
- [x] `extract.py`、`pdfs.py`、`index.py` 改走插座 -> verify: `cd backend && uv run pytest tests/test_snapshot_modules_db.py -k "extract or pdfs or index"`
  ```text
  ======================= 5 passed, 4 deselected in 0.29s ========================
  ```
- [x] `replay.py` 改走插座，保留 `--snapshot-dir` -> verify: `cd backend && uv run pytest tests/test_snapshot_modules_db.py -k replay`
  ```text
  ======================= 1 passed, 8 deselected in 0.24s ========================
  ```
- [x] `SNAPSHOT_DIR` 只剩 `fetch.py` 使用 -> verify: `cd backend && rg -n "SNAPSHOT_DIR" app/`
  ```text
  app/features/sources/fetch.py:45:SNAPSHOT_DIR = Path(__file__).resolve().parents[3] / "data" / "snapshots"
  app/features/sources/fetch.py:58:    """快照放在哪裡由設定決定（ADR-155）；讀寫快照一律從這裡拿，不直接碰 SNAPSHOT_DIR。"""
  app/features/sources/fetch.py:60:        return LocalSnapshotStore(SNAPSHOT_DIR)
  ```
- [x] 真實快照唯讀回歸：改動前後輸出相同，不呼叫 AI -> verify: `cd backend && uv run python -m app.features.scholarships.replay --rule lines --days 30 --snapshot-dir /Users/joe/Develop/scholarship-agent/backend/data/snapshots`
  ```text
  最近 30 天的重抽：861 次
    文字有變：照舊重抽：502
    文字沒變：新規則會擋下：241
    第一次抽（沒有舊版可比）：118
  （改動前的程式輸出完全相同；另比對 415 個來源讀到的原文、段落、PDF 連結與目錄解析，雜湊相同）
  ```
- [x] `scripts/sync_snapshots.py`（增量上傳、`--verify`） -> verify: `cd backend && uv run pytest tests/test_sync_snapshots.py`
  ```text
  ============================== 3 passed in 0.06s ===============================
  ```
- [x] 完整檢查 -> verify: `cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```text
  536 passed, 2 warnings in 2.71s
  All checks passed!
  Success: no issues found in 139 source files
  ```
- [x] 更新 `docs/progress.md` 與上層計畫的勾選 -> verify: `git diff --stat origin/main -- docs`
  ```text
   docs/cloud-deploy-plan.md、docs/cloud-stage2-plan.md、docs/progress.md 已更新，AGENTS.md 的 core 目錄清單加上 storage
  ```
- [x] 開 draft PR（`Closes #51`），CI 全綠 -> verify: `gh pr checks`
  ```text
  PR #57（8d832e9）：3 項檢查通過、0 項失敗
  ```
- [x] **（需使用者提供 GCP 資訊並再次確認）** 建立 `asia-east1` 私有 bucket 並上傳 -> verify: `cd backend && uv run python scripts/sync_snapshots.py --verify`
  ```text
  $ gcloud storage buckets describe gs://scholarship-agent-tw-snapshots
  default_storage_class: STANDARD
  location: ASIA-EAST1
  public_access_prevention: enforced
  uniform_bucket_level_access: true

  $ uv run python scripts/sync_snapshots.py            # 3 分 5 秒
  上傳 5993 個
  本機 5993 個檔案：一致 5993、缺少 0、不同 0
  $ uv run python scripts/sync_snapshots.py --verify   # exit 0
  本機 5993 個檔案：一致 5993、缺少 0、不同 0
  $ gcloud storage du -s gs://scholarship-agent-tw-snapshots
  995576815

  SNAPSHOT_BACKEND=gcs 讀回 58 個檔案（含全部 PDF 與轉錄稿）：58 個與本機相同；缺檔丟 FileNotFoundError
  未登入直接讀檔案或列清單：403
  ```
- [x] 上傳驗證通過後才把 PR 標成 ready -> verify: `gh pr view --json isDraft`
  ```text
  isDraft=false（99f7a29）；Claude 與 Gemini 審查都是 PASS
  ```

## 六、上傳前需要使用者做的事（2026-12-16 全部完成）

1. 提供 GCP 專案 ID 與 bucket 名稱（不是秘密，可以貼在對話）。
2. 自己執行 `gcloud auth application-default login`，讓程式有上傳權限。
3. 看過建立 bucket 的指令後再確認一次（門檻 5：付費服務）。

費用：一次性上傳約 US$0.03（5,993 次 × 每千次 US$0.005，官方價目表的單一區域價）；儲存約 US$0.02／月（官方價目表選 `asia-east1`：Standard 每 GiB 每月 US$0.02 × 0.927 GiB）。

### 使用者選定

- **GCP 專案**：開獎學金專用的新專案 `scholarship-agent-tw`，不放進現有的個人專案；專案 ID 不含日期。帳單由使用者綁定。
- **bucket**：`scholarship-agent-tw-snapshots`，`asia-east1`、Standard、禁止公開存取。

### 再次上傳的指令

每天的檢查仍寫在本機，所以切到 GCS 前要再補傳一次。要指定 `GOOGLE_CLOUD_PROJECT`，否則 Google 套件找不到專案會報錯：

```bash
cd backend && GOOGLE_CLOUD_PROJECT=scholarship-agent-tw GCS_SNAPSHOT_BUCKET=scholarship-agent-tw-snapshots uv run python scripts/sync_snapshots.py
```

## 七、Agent 自行決定

- **上傳磁碟上全部檔案，包含孤兒檔**：不必連資料庫，多出的 160.8 MB 費用可忽略。
- **驗證全部檔案的 MD5，不只抽樣**：列出 bucket 時會一併取得雜湊，不用逐檔下載。
- **驗收不寫死 5,694**：檔案每天增加，改為比對執行當下的本機檔案。
- **`snapshot_store()` 放在 `fetch.py`**：其他模組本來就從這裡匯入 `SNAPSHOT_DIR`，不另開新檔。
- **`extract` 的 green commit（`6c9450c`）當時還有 1 個測試沒過**：測試資料寫錯，使用者同意後在 `664e081` 單獨修正，之後全綠。
- **整個階段用一個 PR**：上傳完成前維持 draft，避免 #51 在上傳前被關閉。
