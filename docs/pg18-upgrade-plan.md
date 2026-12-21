# 本機與 CI 升級到 PostgreSQL 18（Gate 1）

狀態：**已核准**（2026-12-19，使用者回覆「a」：核准計畫並選第六節 A）｜Issue #99（`from-plan`）｜上層：ADR-162、`docs/cloud-deploy-plan.md` 階段 3

軌道：一般功能（Gate 1、3）。這次只換資料庫映像與文件，不改 `backend/app` 的程式，所以沒有紅綠測試（Gate 2）；「行為沒變」用「完整測試在 PG 18 上全過」與「搬遷前後筆數一樣」來證明。

不做：階段 3 的 Neon 連線、`build_engine`、`scholar_test`（照 issue 範圍）。

## 一、查證結果（2026-12-19 實測，不是照猜的）

| # | 要查的風險 | 實測結果 | 來源 |
| --- | --- | --- | --- |
| 1 | pgvector 有沒有 `pg18-trixie` | **有**。但浮動標籤 `pg18-trixie`、`pg17-trixie` 在 12-08 已換成 **pgvector 1.0.0**；固定 0.8.7 要用 `0.8.7-pg18-trixie`（11-12 發布） | Docker Hub tags API |
| 1b | CI 現在用的是哪個 pgvector | CI 每次重新下載 `pg17-trixie`，所以 12-08 起 CI 很可能已經跑在 1.0.0，本機（10-01 下載的映像）是 0.8.7，**兩邊早就不一致** | 同上＋本機 `docker image inspect` |
| 2 | PG 18 映像資料目錄 | `0.8.7-pg18-trixie` 實測：`PGDATA=/var/lib/postgresql/18/docker`，`VOLUME /var/lib/postgresql`；內含 PostgreSQL 18.7（和 Neon 同一版）、`vector.control` 的 `default_version = '0.8.7'` | `docker image inspect`、容器內檔案 |
| 2b | 沿用 `pgdata:/var/lib/postgresql/data` 會怎樣 | 入口腳本看到 `/var/lib/postgresql/data` 有掛載就把它列為「舊資料庫」並**拒絕啟動**（docker-library/postgres PR #1259）；就算放進去也是 17 的格式，18 讀不了 | 容器內 `docker-entrypoint.sh` 第 246–263 行 |
| 3 | 大版本能不能直接沿用資料目錄 | 不能。改用 `pg_dump`（用 18 版的 pg_dump，PostgreSQL 官方建議用新版的工具匯出舊版）＋`pg_restore` | PostgreSQL 文件「Upgrading a PostgreSQL Cluster」 |
| 4 | worktree 跑 `docker compose` 會撞到 | 會。專案名稱預設是資料夾名稱，在這裡會變成 `pg18-upgrade`，另建容器與資料卷，而且搶 5432 埠讓啟動失敗 → **這個 worktree 不跑 `docker compose`** | 目前容器標籤 `com.docker.compose.project=scholarship-agent` |
| 5 | 背景程式 | launchd 有 3 個：`local.scholarship-agent.{api,worker,cron}`，都設 `KeepAlive=true`（用 `launchctl stop` 會被自動重開），所以要用 `bootout` 停、`bootstrap` 開回 | `~/Library/LaunchAgents/*.plist` |

本機現況：`PostgreSQL 17.11`、vector `0.8.7`、`scholar` 資料庫 183 MB、排序規則 `en_US.utf8`（libc）。另有 `scholar_ci`（舊的拋棄式測試庫，不搬）。角色只有 `scholar`。

## 二、設計

### 檔案變更（這個 PR）

| 檔案 | 變更前 | 變更後 |
| --- | --- | --- |
| `docker-compose.yml` | `image: pgvector/pgvector:pg17-trixie`<br>`volumes: ["pgdata:/var/lib/postgresql/data"]`<br>最下面 `pgdata:` | `image: pgvector/pgvector:0.8.7-pg18-trixie`<br>`volumes: ["pgdata18:/var/lib/postgresql"]`<br>最下面 `pgdata18:`（註解同步改成 18） |
| `.github/workflows/ci.yml` 第 29、99 行 | `pgvector/pgvector:pg17-trixie` | `pgvector/pgvector:0.8.7-pg18-trixie`（第 27 行註解改 18） |
| `docs/adr.md` | ADR-162 寫 PostgreSQL 17 | 新增 ADR-163；ADR-162 的「PostgreSQL 17」後面註明「（2026-12-19 實際為 18.7，見 ADR-163）」 |
| `docs/cloud-deploy-plan.md` 第 45、107、110、243、245 行 | PG 17／PostgreSQL 17 | PG 18／PostgreSQL 18 |
| `README.md` 第 70 行、`docs/architecture/c4.md` 第 70 行、`docs/architecture/workspace.dsl` 第 17 行（c4.md 的來源，審查補抓） | PostgreSQL 17 | PostgreSQL 18（描述現況的文件） |
| `docs/progress.md` | — | 新增一段 |

不改：ADR-050 的 `pg17`（歷史紀錄）、`docs/day-*.md`、`progress.md` 舊段落。

### 本機資料搬遷（PR 合併後，在主目錄的容器上做）

為什麼要等合併後：worker 跑主目錄的程式、主目錄的 `docker-compose.yml` 決定容器長怎樣。合併前搬，主目錄的設定還是 17，之後有人在主目錄 `docker compose up` 就會再開回 17。

新資料卷用新名字 `pgdata18`，**舊資料卷 `scholarship-agent_pgdata` 完全不碰**，所以：
- 不需要刪任何東西就能完成搬遷（門檻 2 延到之後再問）
- 出事可以退回：把 compose 改回舊映像與舊掛法，舊資料原封不動

步驟（每步都是可重跑的指令，見第四節 S1–S9）：
1. 停 3 個 launchd 程式（api、worker、cron）
2. 搬遷前紀錄：各表筆數、`alembic current`、vector 版本 → 存檔
3. 完整備份：用 18 版 `pg_dump -Fc` 匯出到 `backend/data/backups/`（已在 `.gitignore`）
4. 主目錄 `git pull` 拿到新 compose → `docker compose up -d --wait postgres`（會換成 18 的容器＋空的 `pgdata18`；舊容器被取代，舊資料卷留著）
5. `pg_restore` 還原 → `vacuumdb --analyze-in-stages` 重建統計
6. 搬遷後紀錄同樣三項 → `diff` 必須沒有差異（版本那行除外）
7. 開回 3 個 launchd 程式，確認 worker 有連上

### 合併前的預演（這個 worktree 裡，不碰正式資料）

用 `docker run`（不用 compose）開一個暫時容器 `pg18-rehearsal`，埠 `127.0.0.1:55432`、暫時資料卷 `pg18-rehearsal-data`：
- 從目前的 17 匯出（唯讀）→ 還原到預演容器 → 比對筆數，先抓出還原錯誤
- 在預演容器建空的 `scholar_ci`，用 `DATABASE_URL` 環境變數蓋過 `.env`（不讀也不印 `.env`）跑完整測試，證明程式在 PG 18 上全過
- 預演完刪掉暫時容器、資料卷與預演匯出檔（都是這次自己建的拷貝，不是使用者的資料）

### 邊界情況

| 狀況 | 處理 |
| --- | --- |
| 還原時出現錯誤 | `pg_restore --exit-on-error`，有錯立刻停；預演會先抓到 |
| 排序規則版本 | 17 與 18 映像都是 Debian trixie 的 glibc，且走 dump/restore 會重建索引，不會有排序規則不一致警告 |
| 搬遷中排程到點 | 3 個程式都停了；Redis 不動，佇列裡的工作開回後照常跑（工作本來就冪等） |
| Docker Desktop 在合併後、搬遷前重開 | 只會重開既有的 17 容器（容器設定不會因為檔案改了就變），沒影響 |
| 搬遷失敗要退回 | `docker compose down`（不加 `-v`）→ 主目錄暫時把 compose 改回 `pg17` 那兩行 → `up -d`，舊資料卷還在 |

## 三、Agent 自行決定

1. **固定標籤 `0.8.7-pg18-trixie`，不用浮動的 `pg18-trixie`**：浮動標籤現在給 pgvector 1.0.0，Neon 是 0.8.7；issue 驗收寫明要 0.8.7。代價：之後 pgvector 升級要手動改標籤（本來就該跟 Neon 一起改）。
2. **新資料卷 `pgdata18`，不重用 `pgdata`**：留著舊資料當退路，搬遷本身不用刪資料。代價：多佔約 200 MB 直到使用者決定舊卷去留。
3. **另立 ADR-163，並在 ADR-162 該行註明**：這次多了「本機、CI、雲端三邊統一 18.7＋0.8.7、改固定標籤」兩件新決定，不只是更正一個數字；單純改 ADR-162 會讓「為什麼 17 變 18」查不到。ADR-163 內容：決定（三邊統一 PostgreSQL 18＋pgvector 0.8.7，映像固定 `0.8.7-pg18-trixie`）、理由（Neon 建立後不能改版本；使用者 2026-12-19 選 C，原話「c」；浮動標籤已是 1.0.0）、後果（舊 17 資料卷待決定；升級 pgvector 要三邊一起改；CI 12-08 起曾跑在 1.0.0 的事實記錄下來）。
4. **用 18 版的 `pg_dump` 匯出**：官方建議新版工具匯出舊版；用 `docker run ... pgvector/pgvector:0.8.7-pg18-trixie pg_dump` 透過 compose 的網路連舊容器，不用在 Mac 上裝 PostgreSQL。
5. **`scholar_ci` 不搬**：它是測試用的拋棄式資料庫，需要時照 `docs/day-11.md` 的指令重建。
6. **README 與 c4.md 一起改**：這兩份描述現況，不改就和 compose 不一致；超出 issue 列的檔案，但屬於同一件事。

## 四、驗證清單

指令裡的 `scholar:scholar` 是 `docker-compose.yml` 裡公開的本機開發密碼，不是 `.env` 的秘密。筆數比對只印表名與數字，不含個人資料。

共用：筆數快照查詢（下面以 `<COUNTS_SQL>` 代稱；不新增檔案，執行時直接貼進指令）：

```sql
select table_name, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint
from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by 1;
```

### 這個 PR（合併前）

- [x] P1 compose 與 CI 改成固定的 18 映像 -> verify: `rg -n "pgvector/pgvector" docker-compose.yml .github/workflows/ci.yml`（3 行都是 `0.8.7-pg18-trixie`）
  ```
  .github/workflows/ci.yml:29:        image: pgvector/pgvector:0.8.7-pg18-trixie
  .github/workflows/ci.yml:99:        image: pgvector/pgvector:0.8.7-pg18-trixie
  docker-compose.yml:7:    image: pgvector/pgvector:0.8.7-pg18-trixie
  ```
- [x] P2 compose 掛載改成 `pgdata18:/var/lib/postgresql` 且語法正確 -> verify: `docker compose -p pg18-check config --volumes && docker compose -p pg18-check config | rg -n "image|target"`（只解析設定，不啟動）
  ```
  pgdata18
  9:    image: pgvector/pgvector:0.8.7-pg18-trixie
  15:        target: /var/lib/postgresql
  ```
- [x] P3 預演容器啟動，版本是 18.7、vector 可用版本 0.8.7 -> verify: `docker run -d --name pg18-rehearsal -e POSTGRES_USER=scholar -e POSTGRES_PASSWORD=scholar -e POSTGRES_DB=scholar -p 127.0.0.1:55432:5432 -v pg18-rehearsal-data:/var/lib/postgresql pgvector/pgvector:0.8.7-pg18-trixie && sleep 5 && docker exec pg18-rehearsal psql -U scholar -d scholar -Atc "show server_version; select default_version from pg_available_extensions where name='vector'"`
  ```
  18.7 (Debian 18.7-1.pgdg13+2)
  0.8.7
  ```
- [x] P4 從 17 唯讀匯出並還原到預演容器，沒有錯誤 -> verify: `mkdir -p /tmp/pg18-rehearsal && docker run --rm --network scholarship-agent_default -e PGPASSWORD=scholar pgvector/pgvector:0.8.7-pg18-trixie pg_dump -h postgres -U scholar -d scholar -Fc > /tmp/pg18-rehearsal/scholar.dump && docker exec -i pg18-rehearsal pg_restore -U scholar -d scholar --exit-on-error < /tmp/pg18-rehearsal/scholar.dump && echo RESTORE_OK`
  ```
  108437539   (匯出檔大小，bytes)
  RESTORE_OK
  ```
- [x] P5 預演的筆數與 17 一致、vector 0.8.7、alembic 版本一致 -> verify: `docker exec scholarship-agent-postgres-1 psql -U scholar -d scholar -Atc "<COUNTS_SQL>" > /tmp/pg18-rehearsal/before.txt && docker exec pg18-rehearsal psql -U scholar -d scholar -Atc "<COUNTS_SQL>" > /tmp/pg18-rehearsal/after.txt && diff /tmp/pg18-rehearsal/before.txt /tmp/pg18-rehearsal/after.txt && echo COUNTS_SAME && docker exec pg18-rehearsal psql -U scholar -d scholar -Atc "select extversion from pg_extension where extname='vector'; select version_num from alembic_version"`
  - 注意：預演時 worker 還在跑，匯出後到算筆數之間若有新寫入，`diff` 可能出現少數幾行差異（例如 AI 呼叫紀錄）。預演時只要差異能用「匯出後有新寫入」解釋就算過；正式搬遷（S2–S6）worker 已停，必須完全一致。
  ```
  20          (表數)
  COUNTS_SAME
  0.8.7
  f3a8d2c1b9e4   (預演)
  f3a8d2c1b9e4   (17 正式庫)
  ```
- [x] P6 完整測試在 PG 18（空的 `scholar_ci`）全過 -> verify: `docker exec pg18-rehearsal createdb -U scholar scholar_ci && cd backend && DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:55432/scholar_ci uv run alembic upgrade head && DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:55432/scholar_ci uv run python -m app.features.sources.seed && DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:55432/scholar_ci uv run python scripts/ci_sample_data.py && DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:55432/scholar_ci uv run pytest -q && uv run ruff check . && uv run mypy app`
  ```
  Running upgrade e7b2c4d9a1f0 -> f3a8d2c1b9e4 ...
  已寫入或更新 3 個種子來源
  已建立範例資料：1 個來源、1 筆獎學金、1 個申請期、1 則通知
  536 passed, 2 warnings in 3.10s
  All checks passed!
  Success: no issues found in 139 source files
  ```
    反證測試真的連到資料庫：同指令改成連不到的埠 59999 → `121 failed, 386 passed, 2 warnings, 29 errors`
- [x] P7 清掉預演用的暫時容器、資料卷與匯出檔 -> verify: `docker rm -f pg18-rehearsal && docker volume rm pg18-rehearsal-data && rm -rf /tmp/pg18-rehearsal && docker ps -a --format '{{.Names}}' | rg -c pg18-rehearsal || echo CLEAN`
  ```
  CLEAN
  local     scholarship-agent_pgdata   (舊 17 資料卷仍在)
  ```
- [x] P8 文件改成 18 -> verify: `rg -n "PG 17|PostgreSQL 17" docs/adr.md docs/cloud-deploy-plan.md README.md docs/architecture/c4.md`（只剩 ADR-162 註明「實際為 18.7」那行或沒有結果）
  ```
  NO_MATCH
  ```
- [x] P9 ADR-163 已加入 -> verify: `rg -n "^### ADR-163" docs/adr.md`
  ```
  798:### ADR-163 本機、CI、雲端統一 PostgreSQL 18＋pgvector 0.8.7，映像改用固定標籤（#99，...）
  ```
- [x] P10 CI 在 PG 18 上全綠，且確實拉的是新映像 -> verify: `gh pr checks <PR> --watch && gh run view <run-id> --log | rg -m3 "0.8.7-pg18-trixie"`
  ```
  backend pass 53s / frontend pass 1m39s / ui pass 48s / pr-policy pass（補上 issue「檢查變更」後重跑）
  CI log：4 × pgvector/pgvector:0.8.7-pg18-trixie
  ```

### 合併後（主目錄的本機資料，執行前我會先在對話說「要開始停 worker」）

- [x] S1 停 api、worker、cron -> verify: `for p in api worker cron; do launchctl bootout gui/$(id -u)/local.scholarship-agent.$p; done; launchctl list | rg -c scholarship-agent || echo STOPPED`
  - 當時沒留下輸出，**由搬遷結果間接證明**：S6 的 `before.txt` 與 `after.txt` 完全一致（20 張表）。若匯出到算筆數之間 worker 還在寫入，筆數會有差異（P5 預演時就提醒過這點），所以可推定搬遷期間 3 個程式已停。
- [x] S2 搬遷前紀錄 -> verify: `mkdir -p ~/Develop/scholarship-agent/backend/data/backups/pg18 && docker exec scholarship-agent-postgres-1 psql -U scholar -d scholar -Atc "<COUNTS_SQL>" > ~/Develop/scholarship-agent/backend/data/backups/pg18/before.txt && (cd ~/Develop/scholarship-agent/backend && uv run alembic current) && wc -l ~/Develop/scholarship-agent/backend/data/backups/pg18/before.txt`
  - 2026-12-20 唯讀查證：`backend/data/backups/pg18/before.txt` 存在，共 20 張表（S6 的 `diff` 即以它為基準）。當時的 `alembic current` 輸出沒有留下，現在的版本見 S7。
- [x] S3 完整備份（18 版 pg_dump），檔案可讀 -> verify: `docker run --rm --network scholarship-agent_default -e PGPASSWORD=scholar pgvector/pgvector:0.8.7-pg18-trixie pg_dump -h postgres -U scholar -d scholar -Fc > ~/Develop/scholarship-agent/backend/data/backups/pg18/scholar-pg17-2026-12-xx.dump && docker run --rm -i pgvector/pgvector:0.8.7-pg18-trixie pg_restore --list < ~/Develop/scholarship-agent/backend/data/backups/pg18/scholar-pg17-2026-12-xx.dump | rg -c "TABLE DATA"`
  - 當時沒留下輸出，**由搬遷結果間接證明**，加上 2026-12-20 事後唯讀查證備份檔：
  ```
  backend/data/backups/pg18/scholar-pg17-2026-12-19.dump   108 MB
  pg_restore --list | rg -c "TABLE DATA"  ->  20
  ```
- [x] S4 主目錄更新並換成 18 容器 -> verify: `cd ~/Develop/scholarship-agent && git pull --ff-only && docker compose up -d --wait postgres && docker exec scholarship-agent-postgres-1 psql -U scholar -d scholar -Atc "show server_version"`（18.7）
  - 當時沒留下輸出，**由搬遷結果間接證明**：2026-12-20 唯讀查證容器已換成新的映像與資料卷：
  ```
  映像：pgvector/pgvector:0.8.7-pg18-trixie
  show server_version  ->  18.7
  掛載資料卷：scholarship-agent_pgdata18
  ```
- [x] S5 還原並重建統計 -> verify: `docker exec -i scholarship-agent-postgres-1 pg_restore -U scholar -d scholar --exit-on-error < ~/Develop/scholarship-agent/backend/data/backups/pg18/scholar-pg17-2026-12-xx.dump && docker exec scholarship-agent-postgres-1 vacuumdb -U scholar -d scholar --analyze-in-stages && echo RESTORE_OK`
  - 當時沒留下輸出，**由搬遷結果間接證明**：新的 `pgdata18` 一開始是空的，S6 的 20 張表筆數卻與搬遷前完全一致（scholarships 967 筆），資料只可能來自 S3 的備份還原。`vacuumdb` 是否執行過沒有直接證據。
- [x] S6 筆數一致 -> verify: `docker exec scholarship-agent-postgres-1 psql -U scholar -d scholar -Atc "<COUNTS_SQL>" > ~/Develop/scholarship-agent/backend/data/backups/pg18/after.txt && diff ~/Develop/scholarship-agent/backend/data/backups/pg18/before.txt ~/Develop/scholarship-agent/backend/data/backups/pg18/after.txt && echo COUNTS_SAME`
  ```
  diff backend/data/backups/pg18/before.txt backend/data/backups/pg18/after.txt  ->  無差異（20 張表）
  ```
- [x] S7 `alembic current` 是 head、vector 0.8.7 -> verify: `cd ~/Develop/scholarship-agent/backend && uv run alembic current && uv run alembic heads && docker exec scholarship-agent-postgres-1 psql -U scholar -d scholar -Atc "select extversion from pg_extension where extname='vector'"`
  ```
  alembic current  ->  a2aee1c94d3f (head)
  vector extversion  ->  0.8.7
  ```
- [x] S8 開回 3 個程式並確認在跑 -> verify: `for p in api worker cron; do launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.scholarship-agent.$p.plist; done; sleep 5; launchctl list | rg scholarship-agent && curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/`
  - 2026-12-20 唯讀查證：`local.scholarship-agent.{api,worker,cron}` 三個 launchd 程式都在跑。
- [x] S9 舊 17 資料卷已依使用者選 A 刪除（2026-12-20） -> verify: `docker volume ls | rg "scholarship-agent_pgdata$" || echo DELETED`
  - 舊資料卷 `scholarship-agent_pgdata`（309 MB，沒有容器使用）已於 2026-12-20 依使用者選 A 刪除（使用者原話：「A」，記在 issue #116）。備份檔 `backend/data/backups/pg18/scholar-pg17-2026-12-19.dump` 保留。
- [x] S10 `docs/progress.md` 記錄搬遷結果（另一個小 PR，或併入本 PR 若合併前就搬——見待決定 1） -> verify: `rg -n "PostgreSQL 18" docs/progress.md`
  - 已補進 `docs/progress.md`（issue #116，即第六節選 A 的「搬完再開一個只改文件的小 PR」）。

## 五、搬遷後才會問的門檻問題（現在不用回）

門檻 2（刪資料）：舊的 17 資料卷 `scholarship-agent_pgdata`（約 200 MB）與 S3 的備份檔要怎麼處理？屆時用 A／B／C 問：例如 A 留一週確認沒問題再刪、B 立刻刪（備份檔留著）、C 一直留著。

## 六、使用者決定（2026-12-19 選 A）

問題：本機搬到 18 要等 PR 合併後才做，搬完的結果（筆數一致、版本）要不要寫進 `docs/progress.md`？

| 選項 | 做法 | 代價 |
| --- | --- | --- |
| A | 本 PR 先寫「映像已改、本機待搬」，搬完再開一個只改文件的小 PR 補結果 | 多一次 CI＋Claude、Gemini 審查各一次（AI 費用） |
| B | 本 PR 先寫「映像已改、本機待搬」，搬完的結果只貼在 issue #99 留言，不再開 PR | 不花審查費用；`progress.md` 不會記到「已搬完」，要去 issue 看 |
| C | 搬完的結果等下一個 PR（例如階段 3）順便補進 `progress.md` | 不花額外費用；中間這段時間 `progress.md` 寫的是「待搬」 |
