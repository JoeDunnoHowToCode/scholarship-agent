"""API 程序的入口（ADR-003：API 與背景 worker 是兩個程序）。

第 1 天只有健康檢查；第 6 天加上個人資料與評分結果的 API；第 9 天加上網頁用的獎學金、問答、通知歷史 API。
"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.features.auth.api import router as auth_router
from app.features.costs.api import router as costs_router
from app.features.matching.api import router as match_router
from app.features.notifications.api import router as event_router
from app.features.profiles.api import router as profile_router
from app.features.scholarships.api import router as scholarship_router
from app.features.scholarships.field_tags_api import router as field_tag_router
from app.features.scholarships.pages import seo_router
from app.features.search.api import router as ask_router
from app.features.search_misses.api import router as search_miss_router
from app.features.settings.api import router as settings_router

# 在 Vercel 公開環境關閉互動式 API 文件與 OpenAPI 網址；本機開發與 python -m app.export_openapi 不受影響
on_vercel = bool(os.environ.get("VERCEL"))
app = FastAPI(
    title="留學獎學金 Agent",
    docs_url=None if on_vercel else "/docs",
    redoc_url=None if on_vercel else "/redoc",
    openapi_url=None if on_vercel else "/openapi.json",
)
app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(match_router)
app.include_router(scholarship_router)
app.include_router(ask_router)
app.include_router(event_router)
app.include_router(settings_router)
app.include_router(costs_router)
app.include_router(search_miss_router)
app.include_router(field_tag_router)
app.include_router(seo_router)


@app.get("/health")
def health() -> dict[str, str]:
    # 只回報「程序活著、能回應請求」
    return {"status": "ok"}


# 做好的網頁（第 9 天，ADR-066）：在 frontend/ 執行 npm run build 產生 dist，由 FastAPI 一起提供，
# 和 API 同一個網址；API 的路由優先。還沒建置時不檢查資料夾，FastAPI 照常啟動（只有 API）
# Vercel 的專案根目錄是 backend/，只認得裡面的檔案，所以那邊建置到 backend/dist（vercel.json），再由 CDN 直接提供
BACKEND = Path(__file__).resolve().parents[1]
FRONTEND_DIST = BACKEND / "dist" if os.environ.get("VERCEL") else BACKEND.parent / "frontend" / "dist"
# 還沒建置 dist 時不掛靜態檔，避免未命中的路徑（含 Vercel 上已關閉的 /docs）回 500
if FRONTEND_DIST.is_dir():
    # 分享得出去的頁面（issue #192）：社群平台的抓取程式送 Accept: */*，app.frontend 只對 text/html 回網頁，
    # 所以明確列出來。新增公開頁面時，這裡和 frontend/src/App.tsx 的路由要一起加
    @app.api_route("/scholarships", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/scholarships/{scholarship_id:int}", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/about", methods=["GET", "HEAD"], include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(FRONTEND_DIST / "index.html")

    app.frontend("/", directory=FRONTEND_DIST, check_dir=False)
