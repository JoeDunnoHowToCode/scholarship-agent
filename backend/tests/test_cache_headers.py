"""訪客的列表與詳細頁可以放進 CDN 快取；登入後與搜尋的回應不行（issue #178）。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.features.auth.session import SESSION_COOKIE
from app.features.scholarships.api import visitor_cache_control
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind
from app.main import app
from app.shared.db import SessionLocal, get_session
from app.shared.settings import settings
from tests.test_search_misses_db import NoCommit

PRIVATE = "private, no-store"


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    # 預設當訪客：google 模式、沒帶登入 Cookie
    monkeypatch.setattr(settings, "auth_mode", "google")
    with SessionLocal() as session:
        app.dependency_overrides[get_session] = lambda: NoCommit(session)
        yield session
        app.dependency_overrides.clear()
        session.rollback()


@pytest.fixture
def detail(db: Session) -> str:
    source = Source(name="Test cache", url=f"https://test-cache-{uuid4()}.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    row = Scholarship(name="Test cache", source_id=source.id, nationality_scope="all", extracted={})
    db.add(row)
    db.flush()
    return f"/api/scholarships/{row.id}"


def cache_of(url: str, **cookies: str) -> str | None:
    response = TestClient(app, cookies=cookies).get(url)
    return response.headers.get("cache-control")


def test_visitor_list_and_detail_can_be_cached_by_the_cdn(detail: str) -> None:
    for url in ("/api/scholarships", "/api/scholarships?open_only=true&country=DE", detail):
        value = cache_of(url)
        assert value is not None and value.startswith("public, max-age=0, s-maxage=")


def test_search_is_never_cached_so_every_miss_is_recorded(detail: str) -> None:
    assert cache_of("/api/scholarships?q=cache") == PRIVATE


def test_signed_in_responses_are_never_cached(detail: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # 帶著登入 Cookie 就不快取，不管 Cookie 還有沒有效
    assert cache_of("/api/scholarships", **{SESSION_COOKIE: "anything"}) == PRIVATE
    assert cache_of(detail, **{SESSION_COOKIE: "anything"}) == PRIVATE
    monkeypatch.setattr(settings, "auth_mode", "local_owner")  # 本機單人模式沒有 Cookie，內容卻是管理員看的
    assert cache_of("/api/scholarships") == PRIVATE
    assert cache_of(detail) == PRIVATE


def test_cached_copy_never_survives_past_midnight_in_taiwan() -> None:
    # 「開放中」「已截止」是後端算的：昨天的回應不能今天還拿出來
    noon = datetime(2026, 12, 27, 4, tzinfo=UTC)
    assert visitor_cache_control(noon) == "public, max-age=0, s-maxage=600, stale-while-revalidate=600"
    before_midnight = datetime(2026, 12, 27, 15, 45, tzinfo=UTC)  # 台灣 23:45
    assert visitor_cache_control(before_midnight) == "public, max-age=0, s-maxage=600, stale-while-revalidate=300"
    last_minutes = datetime(2026, 12, 27, 15, 58, tzinfo=UTC)  # 台灣 23:58
    assert visitor_cache_control(last_minutes) == "public, max-age=0, s-maxage=120, stale-while-revalidate=0"
