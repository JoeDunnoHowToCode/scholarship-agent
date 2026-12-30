"""公開頁面的分享預覽、robots.txt 與 sitemap.xml（issue #203）。"""

import logging
import xml.etree.ElementTree as ET

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import SQLAlchemyError

from app.features.scholarships.api import DbSession, set_cache_header, visitor_visible_ids

logger = logging.getLogger(__name__)

# 全專案唯一的正式網址來源，避免散落在多個檔案裡
SITE_URL = "https://nomoneyfly.vercel.app"
SITE_NAME = "沒錢也要飛"
OG_IMAGE_URL = f"{SITE_URL}/og-image.png"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
STATIC_SITEMAP_PATHS = ("/", "/scholarships", "/about")

seo_router = APIRouter(include_in_schema=False)


def build_sitemap_xml(scholarship_ids: list[int]) -> bytes:
    """用 ElementTree 產生標準 Sitemap 0.9 XML（自動跳脫特殊字元）。"""
    urlset = ET.Element("urlset", {"xmlns": SITEMAP_NS})
    locs = [f"{SITE_URL}{path}" for path in STATIC_SITEMAP_PATHS] + [
        f"{SITE_URL}/scholarships/{scholarship_id}" for scholarship_id in scholarship_ids
    ]
    for loc in locs:
        url_el = ET.SubElement(urlset, "url")
        ET.SubElement(url_el, "loc").text = loc
    return ET.tostring(urlset, encoding="utf-8", xml_declaration=True)


@seo_router.api_route("/robots.txt", methods=["GET", "HEAD"])
def robots_txt(request: Request) -> PlainTextResponse:
    """允許搜尋引擎抓取公開頁與頁面所需的 /api/ 資料，並指向 sitemap。"""
    body = f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n"
    response = PlainTextResponse(body)
    set_cache_header(request, response)
    return response


@seo_router.api_route("/sitemap.xml", methods=["GET", "HEAD"])
def sitemap_xml(request: Request, session: DbSession) -> Response:
    """列出公開靜態頁與訪客看得到的獎學金網址；資料庫失敗時回 503 且不快取。"""
    try:
        ids = visitor_visible_ids(session)
    except SQLAlchemyError:
        logger.warning("產生 sitemap.xml 時無法讀取資料庫", exc_info=True)
        return Response(status_code=503, headers={"Cache-Control": "no-store"})
    response = Response(content=build_sitemap_xml(ids), media_type="application/xml")
    set_cache_header(request, response)
    return response
