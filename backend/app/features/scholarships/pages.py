"""公開頁面的分享預覽、robots.txt 與 sitemap.xml（issue #203）。"""

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse

from app.features.scholarships.api import set_cache_header

# 全專案唯一的正式網址來源，避免散落在多個檔案裡
SITE_URL = "https://nomoneyfly.vercel.app"
SITE_NAME = "沒錢也要飛"
OG_IMAGE_URL = f"{SITE_URL}/og-image.png"

seo_router = APIRouter(include_in_schema=False)


@seo_router.api_route("/robots.txt", methods=["GET", "HEAD"])
def robots_txt(request: Request) -> PlainTextResponse:
    """允許搜尋引擎抓取公開頁與頁面所需的 /api/ 資料，並指向 sitemap。"""
    body = f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n"
    response = PlainTextResponse(body)
    set_cache_header(request, response)
    return response
