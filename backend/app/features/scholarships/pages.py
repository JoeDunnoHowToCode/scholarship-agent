"""公開頁面的分享預覽、robots.txt 與 sitemap.xml（issue #203）。"""

import html
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy import case, column, func, select
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, load_only, selectinload

from app.features.matching.score import describe_cycle
from app.features.scholarships import amounts
from app.features.scholarships.api import (
    DbSession,
    amount_items,
    is_hidden_from_visitor,
    set_cache_header,
    short_name_of,
    visitor_visible_ids,
)
from app.features.scholarships.listing import card_cycle
from app.features.scholarships.models import Scholarship

logger = logging.getLogger(__name__)

# 全專案唯一的正式網址來源，避免散落在多個檔案裡
SITE_URL = "https://nomoneyfly.vercel.app"
SITE_NAME = "沒錢也要飛"
# 換圖時把 v 加 1：社群平台照網址記住圖片，網址不變就會沿用舊圖
OG_IMAGE_URL = f"{SITE_URL}/og-image.png?v=2"
OG_IMAGE_WIDTH = 1200
OG_IMAGE_HEIGHT = 630
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
STATIC_SITEMAP_PATHS = ("/", "/scholarships", "/about")

_TITLE_RE = re.compile(r"<title>.*?</title>", re.DOTALL | re.IGNORECASE)
_OG_TITLE_RE = re.compile(r'<meta\s+property="og:title"\s+content="[^"]*"\s*/?>', re.IGNORECASE)
_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="[^"]*"\s*/?>', re.IGNORECASE)
_OG_DESC_RE = re.compile(r'<meta\s+property="og:description"\s+content="[^"]*"\s*/?>', re.IGNORECASE)
_HEAD_CLOSE_RE = re.compile(r"</head>", re.IGNORECASE)

seo_router = APIRouter(include_in_schema=False)


@dataclass(frozen=True)
class ScholarshipPreview:
    """單筆獎學金頁面的分享預覽資料。"""

    title: str
    description: str | None
    url: str


def page_title(name: str) -> str:
    """分頁標題格式與前端 frontend/src/lib/site.ts 的 siteTitle() 相同。"""
    return f"{name} · {SITE_NAME}"


def render_page_html(base_html: str, *, title: str | None, description: str | None, url: str) -> str:
    """替換 HTML 的標題與說明，並在 </head> 前補上 og:url、canonical、og:image、twitter:card。"""
    rendered = base_html
    if title is not None:
        safe_title = html.escape(title, quote=True)
        # 用 lambda 替換，避免標題含有 \1 或反斜線時被 regex 當成反向參照
        rendered = _TITLE_RE.sub(lambda _: f"<title>{safe_title}</title>", rendered, count=1)
        rendered = _OG_TITLE_RE.sub(
            lambda _: f'<meta property="og:title" content="{safe_title}" />', rendered, count=1
        )
    if description is not None:
        safe_desc = html.escape(description, quote=True)
        rendered = _DESC_RE.sub(lambda _: f'<meta name="description" content="{safe_desc}" />', rendered, count=1)
        rendered = _OG_DESC_RE.sub(
            lambda _: f'<meta property="og:description" content="{safe_desc}" />', rendered, count=1
        )
    if _HEAD_CLOSE_RE.search(rendered):
        safe_url = html.escape(url, quote=True)
        safe_image = html.escape(OG_IMAGE_URL, quote=True)
        extra_tags = (
            f'    <meta property="og:url" content="{safe_url}" />\n'
            f'    <link rel="canonical" href="{safe_url}" />\n'
            f'    <meta property="og:image" content="{safe_image}" />\n'
            f'    <meta property="og:image:width" content="{OG_IMAGE_WIDTH}" />\n'
            f'    <meta property="og:image:height" content="{OG_IMAGE_HEIGHT}" />\n'
            '    <meta name="twitter:card" content="summary_large_image" />\n'
            "  </head>"
        )
        rendered = _HEAD_CLOSE_RE.sub(lambda _: extra_tags, rendered, count=1)
    return rendered


def _preview_row(session: Session, scholarship_id: int, *, require_on_site: bool = False) -> Any | None:
    """只讀預覽需要的欄位與去除原文引用的金額陣列，避免下載整份 extracted 與向量。"""
    extracted = Scholarship.extracted
    item = (
        func.jsonb_array_elements(extracted["amounts"])
        .table_valued(column("value", JSONB), with_ordinality="position", name="item")
        .render_derived()
    )
    amounts_only = select(func.jsonb_agg(aggregate_order_by(item.c.value.op("-")("evidence"), item.c.position)))
    # amounts 為 null 或非陣列時略過 jsonb_array_elements，避免資料庫錯誤
    safe_amounts = case((func.jsonb_typeof(extracted["amounts"]) == "array", amounts_only.scalar_subquery()))
    query = (
        select(
            Scholarship,
            safe_amounts.label("amounts"),
            extracted["verification"]["amounts"].label("amount_statuses"),
            extracted["manual"]["short_name"]["value"].label("short_name"),
            extracted["manual"]["not_for_taiwan"]["value"].label("not_for_taiwan"),
        )
        .where(Scholarship.id == scholarship_id)
        .options(
            load_only(
                Scholarship.id,
                Scholarship.name,
                Scholarship.off_site,
                Scholarship.duplicate_of,
                Scholarship.nationality_scope,
                Scholarship.nationalities,
                raiseload=True,
            ),
            selectinload(Scholarship.cycles),
        )
    )
    if require_on_site:
        query = query.where(Scholarship.off_site.is_(False))
    return session.execute(query).first()


def scholarship_preview(session: Session, scholarship_id: int, now: datetime) -> ScholarshipPreview | None:
    """查詢訪客看得到的單筆獎學金預覽資訊；不存在或不可見回傳 None。"""
    result = _preview_row(session, scholarship_id)
    if result is None:
        return None
    row: Scholarship = result.Scholarship
    if row.off_site:
        if row.duplicate_of is None:
            return None
        result = _preview_row(session, row.duplicate_of, require_on_site=True)
        if result is None:
            return None
        row = result.Scholarship
    if is_hidden_from_visitor(row.nationality_scope, row.nationalities, result.not_for_taiwan):
        return None

    short = short_name_of({"manual": {"short_name": {"value": result.short_name}}})
    title = page_title(short or row.name)
    amount_headline = amounts.headline(
        amount_items({"amounts": result.amounts or [], "verification": {"amounts": result.amount_statuses or []}})
    )
    shown = card_cycle(list(row.cycles), None)
    deadline_line = describe_cycle(shown, now, label=False, inferred_note=False) if shown else None
    parts: list[str] = []
    if amount_headline:
        parts.append(f"補助：{amount_headline}")
    if deadline_line:
        parts.append(f"申請時間：{deadline_line}")
    return ScholarshipPreview(
        title=title,
        description="｜".join(parts) or None,
        url=f"{SITE_URL}/scholarships/{row.id}",
    )


def build_sitemap_xml(scholarship_ids: list[int]) -> bytes:
    """用 ElementTree 產生標準 Sitemap 0.9 XML（自動跳脫特殊字元）。"""
    urlset = ET.Element("urlset", {"xmlns": SITEMAP_NS})
    locs = [f"{SITE_URL}{path}" for path in STATIC_SITEMAP_PATHS] + [
        f"{SITE_URL}/scholarships/{scholarship_id}" for scholarship_id in scholarship_ids
    ]
    for loc in locs:
        url_el = ET.SubElement(urlset, "url")
        ET.SubElement(url_el, "loc").text = loc
    return bytes(ET.tostring(urlset, encoding="utf-8", xml_declaration=True))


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


def register_pages(target: FastAPI, dist: Path) -> None:
    """在 app.frontend() 之前註冊公開頁面，確保社群爬蟲與 Vercel 都進到這裡。"""
    index_path = dist / "index.html"

    def html_response(request: Request, body: str) -> HTMLResponse:
        response = HTMLResponse(body)
        set_cache_header(request, response)
        return response

    @target.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def home_page(request: Request) -> HTMLResponse:
        body = render_page_html(index_path.read_text(encoding="utf-8"), title=None, description=None, url=f"{SITE_URL}/")
        return html_response(request, body)

    @target.api_route("/scholarships", methods=["GET", "HEAD"], include_in_schema=False)
    def list_page(request: Request) -> HTMLResponse:
        body = render_page_html(
            index_path.read_text(encoding="utf-8"),
            title=page_title("獎學金"),
            description="瀏覽所有歐洲留學獎學金，依國家、學位、補助額度與申請截止日篩選。",
            url=f"{SITE_URL}/scholarships",
        )
        return html_response(request, body)

    @target.api_route("/about", methods=["GET", "HEAD"], include_in_schema=False)
    def about_page(request: Request) -> HTMLResponse:
        body = render_page_html(
            index_path.read_text(encoding="utf-8"),
            title=page_title("關於"),
            description="說明「沒錢也要飛」如何整理歐洲留學獎學金、資料來源與三關核對流程。",
            url=f"{SITE_URL}/about",
        )
        return html_response(request, body)

    @target.api_route("/scholarships/{scholarship_id:int}", methods=["GET", "HEAD"], include_in_schema=False)
    def detail_page(scholarship_id: int, request: Request, session: DbSession) -> HTMLResponse:
        base_html = index_path.read_text(encoding="utf-8")
        try:
            preview = scholarship_preview(session, scholarship_id, datetime.now(UTC))
        except SQLAlchemyError:
            logger.warning("讀取獎學金 %s 的分享預覽失敗，改回原始網頁", scholarship_id, exc_info=True)
            return HTMLResponse(base_html, headers={"Cache-Control": "no-store"})
        if preview is None:
            return html_response(request, base_html)
        body = render_page_html(base_html, title=preview.title, description=preview.description, url=preview.url)
        return html_response(request, body)
