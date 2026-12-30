"""分享連結預覽圖、HTML meta、robots.txt 與 sitemap.xml（issue #203）。"""

import struct
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.features.auth.session import SESSION_COOKIE
from app.features.scholarships.models import Scholarship, ScholarshipStatus
from app.features.sources.models import Source, SourceKind
from app.main import app
from app.shared.db import SessionLocal, engine, get_session
from app.shared.settings import settings
from tests.test_search_misses_db import NoCommit

ROOT = Path(__file__).resolve().parents[2]
OG_IMAGE_PATH = ROOT / "frontend" / "public" / "og-image.png"
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
NOISE = "x" * 200_000


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    monkeypatch.setattr(settings, "auth_mode", "google")
    with SessionLocal() as session:
        app.dependency_overrides[get_session] = lambda: NoCommit(session)
        try:
            yield session
        finally:
            app.dependency_overrides.clear()
            session.rollback()


def add_scholarship(session: Session, *, extracted: dict[str, Any] | None = None, **fields: Any) -> Scholarship:
    source = Source(name="Test preview", url=f"https://test-preview-{uuid4()}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    defaults: dict[str, Any] = {
        "name": "Test preview scholarship",
        "source_id": source.id,
        "nationality_scope": "all",
        "nationalities": [],
        "extracted": extracted if extracted is not None else {},
    }
    row = Scholarship(**(defaults | fields))
    session.add(row)
    session.flush()
    return row


@pytest.fixture
def received() -> Iterator[list[int]]:
    """每次查詢從資料庫收到幾 bytes。"""
    sizes: list[int] = []

    def measure(_conn: Any, cursor: Any, *_: Any) -> None:
        result = cursor.pgresult
        sizes.append(sum(len(result.get_value(i, j) or b"") for i in range(result.ntuples) for j in range(result.nfields)))

    event.listen(engine, "after_cursor_execute", measure)
    try:
        yield sizes
    finally:
        event.remove(engine, "after_cursor_execute", measure)


def test_og_image_is_1200x630_png() -> None:
    assert OG_IMAGE_PATH.is_file(), f"找不到全站分享預覽圖：{OG_IMAGE_PATH}"
    data = OG_IMAGE_PATH.read_bytes()
    # PNG 檔頭簽名為 8 bytes，接著是 IHDR chunk（長度 4 bytes + "IHDR" 4 bytes + 寬 4 bytes + 高 4 bytes）
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (1200, 630)


def test_robots_txt_allows_public_pages_and_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "google")
    client = TestClient(app)

    res = client.get("/robots.txt")
    assert res.status_code == 200
    assert res.headers["content-type"] == "text/plain; charset=utf-8"
    assert "User-agent: *" in res.text
    assert "Allow: /" in res.text
    assert "Disallow: /api/" not in res.text
    assert "Sitemap: https://nomoneyfly.vercel.app/sitemap.xml" in res.text
    assert res.headers["cache-control"].startswith("public, max-age=0, s-maxage=")

    head = client.head("/robots.txt")
    assert head.status_code == 200
    assert head.headers["content-type"] == "text/plain; charset=utf-8"
    assert head.text == ""

    # 帶登入 Cookie 或 local_owner 模式不進 CDN 快取
    signed_in = TestClient(app, cookies={SESSION_COOKIE: "anything"}).get("/robots.txt")
    assert signed_in.headers["cache-control"] == "private, no-store"
    monkeypatch.setattr(settings, "auth_mode", "local_owner")
    assert client.get("/robots.txt").headers["cache-control"] == "private, no-store"

    # 不出現在 OpenAPI 定義裡
    openapi = client.get("/openapi.json").json()
    assert "/robots.txt" not in openapi["paths"]


def test_sitemap_xml_lists_only_public_pages_and_visible_scholarships(
    db: Session, received: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    visible = add_scholarship(
        db,
        extracted={"summary": [{"text": NOISE}], "manual": {"not_for_taiwan": {"value": False, "evidence": [NOISE]}}},
        embedding=[0.123456789] * 1536,
    )
    only_kz = add_scholarship(db, nationality_scope="listed", nationalities=["KZ"])
    exclude_tw = add_scholarship(db, nationality_scope="excluded", nationalities=["TW"])
    marked_hidden = add_scholarship(db, extracted={"manual": {"not_for_taiwan": {"value": True}}})
    archived = add_scholarship(db, status=ScholarshipStatus.ARCHIVED)
    duplicate = add_scholarship(db, duplicate_of=visible.id)
    off_site = add_scholarship(db, off_site=True)
    db.expire_all()
    received.clear()

    client = TestClient(app)
    res = client.get("/sitemap.xml")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/xml")
    assert res.headers["cache-control"].startswith("public, max-age=0, s-maxage=")
    assert max(received) < len(NOISE) / 2

    root = ET.fromstring(res.text)
    locs = {el.text for el in root.findall("sm:url/sm:loc", SITEMAP_NS)}
    assert "https://nomoneyfly.vercel.app/" in locs
    assert "https://nomoneyfly.vercel.app/scholarships" in locs
    assert "https://nomoneyfly.vercel.app/about" in locs
    assert f"https://nomoneyfly.vercel.app/scholarships/{visible.id}" in locs
    for hidden_row in (only_kz, exclude_tw, marked_hidden, archived, duplicate, off_site):
        assert f"https://nomoneyfly.vercel.app/scholarships/{hidden_row.id}" not in locs

    head = client.head("/sitemap.xml")
    assert head.status_code == 200
    assert head.text == ""

    signed_in = TestClient(app, cookies={SESSION_COOKIE: "anything"}).get("/sitemap.xml")
    assert signed_in.headers["cache-control"] == "private, no-store"
    monkeypatch.setattr(settings, "auth_mode", "local_owner")
    assert client.get("/sitemap.xml").headers["cache-control"] == "private, no-store"

    assert "/sitemap.xml" not in client.get("/openapi.json").json()["paths"]


def test_sitemap_xml_returns_503_when_database_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "google")

    class BrokenSession:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT 1", {}, RuntimeError("db down"))

    app.dependency_overrides[get_session] = lambda: BrokenSession()
    try:
        res = TestClient(app).get("/sitemap.xml")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 503
    assert res.headers["cache-control"] == "no-store"
