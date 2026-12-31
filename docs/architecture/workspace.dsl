// 整體大地圖的來源。這個檔案是手寫的：加減方塊或箭頭時改這裡，
// 再跑 scripts/gen-docs.sh c4 重新產生 c4.md。
//
// 用的是 C4 模型的前兩層：
//   第 1 層（系統情境）：這個系統、使用它的人、它依賴的外部服務。
//   第 2 層（容器）：系統裡各自獨立執行的幾大塊（網頁、API、worker、資料庫、佇列）。
// 方塊裡面的細節（端點、資料表、模組依賴）不畫在這裡；資料表看 db/README.md。
workspace "留學獎學金 Agent" "自動收集歐洲留學獎學金，依使用者條件評分並通知。" {

    model {
        visitor = person "訪客" "免登入在公開網站「沒錢也要飛」查歐洲留學獎學金的人。"
        user = person "擁有者（本人）" "在 Mac 本機管理工作台、編輯個人條件、看評分與收通知的人。"

        agent = softwareSystem "沒錢也要飛｜留學獎學金 Agent" "收集獎學金、抽取並核對條件；公開唯讀網站跑在 Vercel＋Neon，每日檢查、個人資料與工作台留在 Mac。" {
            web = container "本機工作台前端" "列出獎學金與所需文件、編輯個人條件、提問、看紀錄與費用。" "React、TypeScript、Vite"
            api = container "本機後端 API" "提供 /api 給工作台前端；建置過的前端網頁也由它一起提供。" "Python、FastAPI"
            worker = container "背景 worker 與排程" "每天抓網頁、抽取獎學金資料、評分、找新網址、送通知，收尾後單向同步公開資料到 Neon。" "Python、RQ、launchd"
            db = container "本機資料庫" "唯一真實資料庫：獎學金、來源、快照、個人條件、評分、AI 呼叫紀錄；文件片段的向量。" "PostgreSQL 18、pgvector" "Database"
            queue = container "工作佇列" "排隊等 worker 執行的工作。" "Redis 7" "Queue"
            cloudWeb = container "公開網站與唯讀 API（Vercel）" "提供「沒錢也要飛」公開網頁與唯讀 /api（CDN 快取 10 分鐘，不含登入與 AI 呼叫）。" "Vercel（新加坡）、FastAPI、React"
            cloudDb = container "雲端公開資料庫（Neon）" "只存公開獎學金欄位與訪客搜不到的字，不含個人資料與原始網頁。" "Neon PostgreSQL 18（新加坡）" "Database"
        }

        sites = softwareSystem "獎學金網站" "大學與基金會公布獎學金的網頁與 PDF。" "External"
        gemini = softwareSystem "Gemini" "Google 的 AI 模型：抽取、評分、問答、產生向量。" "External"
        tavily = softwareSystem "Tavily" "網頁搜尋服務：找新的獎學金來源。" "External"
        telegram = softwareSystem "Telegram" "把通知送到使用者手機。" "External"

        // 第 1 層的箭頭
        visitor -> agent "免登入查獎學金（Vercel 公開網站）"
        user -> agent "管理工作台、填個人條件、問答（Mac 本機）"
        agent -> sites "抓網頁與 PDF"
        agent -> gemini "抽取、評分、問答（不送可識別個人的資料）"
        agent -> tavily "搜尋新來源（手動）"
        agent -> telegram "送通知"
        telegram -> user "通知訊息"

        // 第 2 層的箭頭
        visitor -> cloudWeb "瀏覽公開網站（nomoneyfly.vercel.app）" "HTTPS"
        cloudWeb -> cloudDb "讀公開資料、寫搜不到的字" "SQLAlchemy、NullPool"
        worker -> cloudDb "每日檢查收尾後單向同步公開資料、帶回搜不到的字" "PostgreSQL COPY"
        user -> web "用瀏覽器操作"
        web -> api "呼叫 /api" "HTTP、JSON"
        api -> db "讀寫" "SQLAlchemy"
        api -> queue "放入工作" "RQ"
        api -> gemini "問答" "HTTPS"
        queue -> worker "交付工作" "RQ"
        worker -> db "讀寫" "SQLAlchemy"
        worker -> sites "抓網頁與 PDF" "HTTPS"
        worker -> gemini "抽取、評分、產生向量" "HTTPS"
        worker -> tavily "搜尋新來源" "HTTPS"
        worker -> telegram "送通知" "HTTPS"
    }

    views {
        systemContext agent "SystemContext" "第 1 層：系統、使用者與外部服務" {
            title "第 1 層：系統情境"
            include *
            autoLayout lr
        }

        container agent "Containers" "第 2 層：系統裡各自執行的幾大塊" {
            title "第 2 層：容器"
            include *
            autoLayout lr
        }

        // 方塊上的類型標籤（預設是英文的 Person、Software System、Container）
        terminology {
            person "人"
            softwareSystem "軟體系統"
            container "容器"
        }
    }
}
