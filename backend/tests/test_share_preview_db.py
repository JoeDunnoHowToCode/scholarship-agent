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


def run_app_with_index(tmp_path: Path, paths: list[tuple[str, str]]) -> list[tuple[int, str, str, str]]:
    """複製 app/、prompts/ 與真實 frontend/index.html 到暫存目錄，另開程序測 main.py 的公開頁。"""
    import json
    import os
    import shutil
    import subprocess
    import sys

    backend_src = ROOT / "backend"
    backend = tmp_path / "backend"
    shutil.copytree(backend_src / "app", backend / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(backend_src / "prompts", backend / "prompts")
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    shutil.copy2(ROOT / "frontend" / "index.html", dist / "index.html")
    program = """
import json, sys
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app, follow_redirects=False)
out = []
for method, path in json.loads(sys.argv[1]):
    res = client.request(method, path)
    out.append([res.status_code, res.headers.get("content-type", ""), res.headers.get("cache-control", ""), res.text])
print(json.dumps(out))
"""
    env = {
        "PATH": os.environ["PATH"],
        "HOME": os.environ["HOME"],
        "PYTHONPATH": str(backend),
        # 1 號埠沒有人在聽：靜態公開頁不該依賴資料庫
        "DATABASE_URL": "postgresql://someone:secret@127.0.0.1:1/nothing",
        "REDIS_URL": "redis://127.0.0.1:1/0",
    }
    done = subprocess.run([sys.executable, "-c", program, json.dumps(paths)], cwd=backend, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return [(status, kind, cache, body) for status, kind, cache, body in json.loads(done.stdout)]


def test_public_static_pages_have_own_meta_and_cache_headers(tmp_path: Path) -> None:
    reqs = [("GET", "/"), ("GET", "/scholarships"), ("GET", "/about"), ("HEAD", "/scholarships")]
    answers = run_app_with_index(tmp_path, reqs)

    home, listing, about, listing_head = answers
    for status, kind, cache, _ in answers:
        assert status == 200
        assert kind == "text/html; charset=utf-8"
        assert cache.startswith("public, max-age=0, s-maxage=")
    assert listing_head[3] == ""

    # 首頁保留原本的標題與說明，並補上 og:url、canonical、og:image、twitter:card
    assert "<title>沒錢也要飛｜Find Scholarship 留學獎學金整理</title>" in home[3]
    assert '<meta property="og:url" content="https://nomoneyfly.vercel.app/" />' in home[3]
    assert '<link rel="canonical" href="https://nomoneyfly.vercel.app/" />' in home[3]
    assert '<meta property="og:image" content="https://nomoneyfly.vercel.app/og-image.png?v=2" />' in home[3]
    assert '<meta property="og:image:width" content="1200" />' in home[3]
    assert '<meta property="og:image:height" content="630" />' in home[3]
    assert '<meta name="twitter:card" content="summary_large_image" />' in home[3]

    # 列表頁與關於頁有各自標題、說明、og:url、canonical、og:image
    for html_body, expected_title, expected_path in (
        (listing[3], "獎學金 · 沒錢也要飛", "/scholarships"),
        (about[3], "關於 · 沒錢也要飛", "/about"),
    ):
        assert f"<title>{expected_title}</title>" in html_body
        assert f'<meta property="og:title" content="{expected_title}" />' in html_body
        assert '<meta name="description" content="留學獎學金整理：' not in html_body
        assert '<meta property="og:description" content="留學獎學金整理：' not in html_body
        assert f'<meta property="og:url" content="https://nomoneyfly.vercel.app{expected_path}" />' in html_body
        assert f'<link rel="canonical" href="https://nomoneyfly.vercel.app{expected_path}" />' in html_body
        assert '<meta property="og:image" content="https://nomoneyfly.vercel.app/og-image.png?v=2" />' in html_body
        assert '<meta name="twitter:card" content="summary_large_image" />' in html_body


def make_detail_client(tmp_path: Path, session_override: Any, *, cookies: dict[str, str] | None = None) -> tuple[TestClient, str]:
    import shutil

    from fastapi import FastAPI

    from app.features.scholarships.pages import register_pages

    dist = tmp_path / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    shutil.copy2(ROOT / "frontend" / "index.html", dist / "index.html")
    test_app = FastAPI()
    register_pages(test_app, dist)
    test_app.dependency_overrides[get_session] = lambda: session_override
    return TestClient(test_app, cookies=cookies), index_html


def test_scholarship_page_uses_short_name_amount_deadline_and_cache(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.features.scholarships.models import Cycle

    now = datetime.now(UTC)
    row = add_scholarship(
        db,
        name="Long Official Scholarship Name",
        extracted={
            "manual": {"short_name": {"value": "Short Grant"}},
            "amounts": [{"kind": "living_allowance", "value": 1400, "currency": "EUR", "period": "month", "evidence": "EUR 1,400"}],
            "verification": {"amounts": ["supported"]},
        },
    )
    db.add(Cycle(scholarship_id=row.id, opens_at=now - timedelta(days=5), closes_at=now + timedelta(days=30), status="open", funding="scholarship", verification="supported"))
    db.flush()

    client, _ = make_detail_client(tmp_path, NoCommit(db))
    res = client.get(f"/scholarships/{row.id}")
    assert res.status_code == 200
    assert res.headers["content-type"] == "text/html; charset=utf-8"
    assert res.headers["cache-control"].startswith("public, max-age=0, s-maxage=")
    assert "<title>Short Grant · 沒錢也要飛</title>" in res.text
    assert '<meta property="og:title" content="Short Grant · 沒錢也要飛" />' in res.text
    assert "補助：每月 1,400 EUR" in res.text
    assert "申請時間：" in res.text
    assert "開放中" in res.text
    assert f'<meta property="og:url" content="https://nomoneyfly.vercel.app/scholarships/{row.id}" />' in res.text
    assert f'<link rel="canonical" href="https://nomoneyfly.vercel.app/scholarships/{row.id}" />' in res.text
    assert '<meta property="og:image" content="https://nomoneyfly.vercel.app/og-image.png?v=2" />' in res.text
    assert '<meta name="twitter:card" content="summary_large_image" />' in res.text

    head = client.head(f"/scholarships/{row.id}")
    assert head.status_code == 200
    assert head.text == ""

    signed_in, _ = make_detail_client(tmp_path, NoCommit(db), cookies={SESSION_COOKIE: "anything"})
    assert signed_in.get(f"/scholarships/{row.id}").headers["cache-control"] == "private, no-store"
    monkeypatch.setattr(settings, "auth_mode", "local_owner")
    assert client.get(f"/scholarships/{row.id}").headers["cache-control"] == "private, no-store"


def test_scholarship_page_falls_back_to_name_and_omits_missing_fields(db: Session, tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from app.features.scholarships.models import Cycle

    now = datetime.now(UTC)
    no_amount = add_scholarship(db, name="Deadline Only Award", extracted={"amounts": None})
    db.add(Cycle(scholarship_id=no_amount.id, closes_at=now + timedelta(days=20), status="open", funding="scholarship", verification="supported"))
    only_amount = add_scholarship(
        db,
        name="Amount Only Award",
        extracted={
            "amounts": [{"kind": "living_allowance", "value": 900, "currency": "EUR", "period": "month", "evidence": "EUR 900"}],
            "verification": {"amounts": ["supported"]},
        },
    )
    neither = add_scholarship(db, name="Plain Award", extracted={})
    db.flush()

    client, _ = make_detail_client(tmp_path, NoCommit(db))

    body_a = client.get(f"/scholarships/{no_amount.id}").text
    assert "<title>Deadline Only Award · 沒錢也要飛</title>" in body_a
    assert "補助：" not in body_a
    assert "申請時間：" in body_a

    body_b = client.get(f"/scholarships/{only_amount.id}").text
    assert "<title>Amount Only Award · 沒錢也要飛</title>" in body_b
    assert '<meta name="description" content="補助：每月 900 EUR" />' in body_b
    assert "申請時間：" not in body_b

    body_c = client.get(f"/scholarships/{neither.id}").text
    assert "<title>Plain Award · 沒錢也要飛</title>" in body_c
    assert '<meta name="description" content="留學獎學金整理：收錄全額津貼與部分學費減免，寫清楚金額、申請門檻與截止日。" />' in body_c


def test_scholarship_page_escapes_html_and_backslashes(db: Session, tmp_path: Path) -> None:
    tricky = '<script>alert("x")</script> & \'y\' \\1'
    row = add_scholarship(db, name=tricky, extracted={})
    client, _ = make_detail_client(tmp_path, NoCommit(db))

    body = client.get(f"/scholarships/{row.id}").text
    assert "<script>alert" not in body
    expected = "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &#x27;y&#x27; \\1 · 沒錢也要飛"
    assert f"<title>{expected}</title>" in body
    assert f'<meta property="og:title" content="{expected}" />' in body


def test_scholarship_page_hides_ineligible_unlinked_and_missing_records(db: Session, tmp_path: Path) -> None:
    only_kz = add_scholarship(db, name="Secret KZ Only", nationality_scope="listed", nationalities=["KZ"])
    exclude_tw = add_scholarship(db, name="Secret No TW", nationality_scope="excluded", nationalities=["TW"])
    marked = add_scholarship(db, name="Secret Marked", extracted={"manual": {"not_for_taiwan": {"value": True}}})
    unlinked = add_scholarship(db, name="Secret Offsite", off_site=True)
    db.flush()

    client, base_html = make_detail_client(tmp_path, NoCommit(db))
    for hidden_id in (only_kz.id, exclude_tw.id, marked.id, unlinked.id, 999_999_999):
        res = client.get(f"/scholarships/{hidden_id}")
        assert res.status_code == 200
        assert res.text == base_html
        assert f"/scholarships/{hidden_id}" not in res.text
        assert "Secret " not in res.text


def test_scholarship_page_resolves_off_site_lead_to_visible_representative(db: Session, tmp_path: Path) -> None:
    rep = add_scholarship(db, name="Official Representative")
    lead = add_scholarship(db, name="Lead Card Name", off_site=True, duplicate_of=rep.id)
    hidden_rep = add_scholarship(db, name="Hidden Rep", nationality_scope="excluded", nationalities=["TW"])
    hidden_lead = add_scholarship(db, name="Hidden Lead", off_site=True, duplicate_of=hidden_rep.id)
    db.flush()

    client, base_html = make_detail_client(tmp_path, NoCommit(db))
    res = client.get(f"/scholarships/{lead.id}")
    assert res.status_code == 200
    assert "<title>Official Representative · 沒錢也要飛</title>" in res.text
    assert f'<link rel="canonical" href="https://nomoneyfly.vercel.app/scholarships/{rep.id}" />' in res.text
    assert "Lead Card Name" not in res.text

    hidden_res = client.get(f"/scholarships/{hidden_lead.id}")
    assert hidden_res.status_code == 200
    assert hidden_res.text == base_html


def test_scholarship_page_reads_only_needed_columns(db: Session, received: list[int], tmp_path: Path) -> None:
    row = add_scholarship(
        db,
        name="Slim Detail",
        extracted={
            "requirements": NOISE,
            "summary": [{"text": NOISE}],
            "amounts": [{"kind": "living_allowance", "value": 1200, "currency": "EUR", "period": "month", "evidence": NOISE}],
            "verification": {"amounts": ["supported"]},
        },
        embedding=[0.123456789] * 1536,
    )
    row_id = row.id
    db.expire_all()
    received.clear()

    client, _ = make_detail_client(tmp_path, NoCommit(db))
    res = client.get(f"/scholarships/{row_id}")
    assert res.status_code == 200
    assert "補助：每月 1,200 EUR" in res.text
    assert max(received) < len(NOISE) / 2


def test_scholarship_page_returns_base_html_when_database_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "google")

    class BrokenSession:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT 1", {}, RuntimeError("db down"))

    client, base_html = make_detail_client(tmp_path, BrokenSession())
    res = client.get("/scholarships/70")
    assert res.status_code == 200
    assert res.text == base_html
    assert res.headers["cache-control"] == "no-store"
