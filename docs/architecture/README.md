# 架構圖

兩張圖，各回答一個問題。在 GitHub 上點連結就能看，Mermaid 圖會自動顯示。

| 想知道什麼 | 看哪裡 | 怎麼來的 |
| --- | --- | --- |
| 整個系統有哪幾大塊、連到哪些外部服務 | [c4.md](c4.md) | 手寫 [workspace.dsl](workspace.dsl)，Structurizr 匯出成圖 |
| 有哪些資料表、怎麼互相關聯 | [db/README.md](db/README.md)（ER 圖），每張表各有一頁 | tbls 讀資料庫的結構 |

為什麼這樣設計，看 [docs/adr.md](../adr.md)。

## 每一張在看什麼

### 整體大地圖

用 C4 模型的前兩層。C4 是一套畫架構圖的慣例，像地圖的縮放：第 1 層看「這個系統和外面的人、外面的服務」，第 2 層放大看「系統裡各自獨立執行的幾大塊」（網頁前端、後端 API、背景 worker、資料庫、工作佇列）。

這張圖是人寫的。加減外部服務或大方塊時，要記得改 `workspace.dsl` 再重新產生。

### 資料表與關係

ER 圖（Entity-Relationship，實體關係圖）畫出每張表和表之間的外鍵。資料表的來源是 `backend/migrations/` 的遷移腳本；tbls 連到跑完 `alembic upgrade head` 的資料庫，只讀結構，不讀任何一列資料。

## 這些圖可能過期

CI 不檢查這兩張圖（使用者 2026-12-08 的決定：只留圖、不加檢查）。圖是 **2026-12-12** 產生的；之後加了遷移腳本或改了系統的大方塊，要看最新的圖就重新產生。

## 重新產生

```bash
scripts/gen-docs.sh       # 兩張都做
scripts/gen-docs.sh db    # 只做資料表
scripts/gen-docs.sh c4    # 只做大地圖
```

需要先準備好：

- `db`：`docker compose up -d`、`cd backend && uv run alembic upgrade head`，並安裝 tbls（`brew install k1LoW/tap/tbls`）
- `c4`：Docker 開著

跑完把 `docs/architecture/` 裡的變動一起提交。
