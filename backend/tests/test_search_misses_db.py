"""記錄訪客搜不到的字（issue #118）。

真的資料庫：每個測試在一個交易裡跑，結束時整筆回滾，不污染開發資料庫。
API 的 commit 換成 flush（NoCommit），所以寫入只在這個交易裡看得到。
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.features.search_misses.models import SearchMiss
from app.features.sources.models import Source, SourceKind
from app.main import app
from app.shared.db import SessionLocal, get_session
from app.shared.settings import settings


class NoCommit:
    """將 API 的 commit 轉為 flush，測試結束整筆交易回滾。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def commit(self) -> None:
        self.session.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.session, name)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    # 預設當訪客：google 模式、沒帶登入 Cookie
    monkeypatch.setattr(settings, "auth_mode", "google")
    monkeypatch.delenv("VERCEL", raising=False)
    session = SessionLocal()
    session.execute(delete(SearchMiss))  # 從空表開始（只在這個交易裡）
    app.dependency_overrides[get_session] = lambda: NoCommit(session)
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.rollback()
        session.close()


def miss_count(db: Session, query: str) -> int | None:
    return db.scalar(select(SearchMiss.count).where(SearchMiss.query == query))


def test_visitor_zero_result_search_is_counted(db: Session) -> None:
    word = f"nothing-matches-{uuid4().hex}"
    client = TestClient(app)

    first = client.get("/api/scholarships", params={"q": word})
    assert first.status_code == 200
    assert first.json()["rows"] == []
    assert miss_count(db, word) == 1

    client.get("/api/scholarships", params={"q": word})
    assert miss_count(db, word) == 2


def test_search_with_results_is_not_counted(db: Session) -> None:
    tag = uuid4().hex
    source = Source(name=f"Miss Test Source {tag}", url=f"https://miss-test-{tag}.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    db.add(Scholarship(source_id=source.id, name=f"FindableGrant-{tag}", countries=["FR"], degrees=["master"],
                       nationality_scope="all", nationalities=[], extracted={}))
    db.flush()

    response = TestClient(app).get("/api/scholarships", params={"q": f"FindableGrant-{tag}"})
    assert len(response.json()["rows"]) == 1
    assert db.scalar(select(func.count()).select_from(SearchMiss)) == 0


def test_zero_results_with_another_filter_is_not_counted(db: Session) -> None:
    # 有其他篩選時 0 筆，可能是篩選太嚴，不算搜不到
    response = TestClient(app).get("/api/scholarships", params={"q": f"nothing-{uuid4().hex}", "degree": "phd"})
    assert response.json()["rows"] == []
    assert db.scalar(select(func.count()).select_from(SearchMiss)) == 0


def test_admin_search_is_not_counted(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "local_owner")  # 本機擁有者＝管理員
    monkeypatch.setattr(settings, "google_api_key", None)  # 不呼叫真的語意搜尋
    response = TestClient(app).get("/api/scholarships", params={"q": f"nothing-{uuid4().hex}"})
    assert response.json()["rows"] == []
    assert db.scalar(select(func.count()).select_from(SearchMiss)) == 0


def test_spacing_and_case_variants_count_as_one_word(db: Session) -> None:
    tag = uuid4().hex[:8]
    client = TestClient(app)
    client.get("/api/scholarships", params={"q": f"  Nowhere{tag}   Design  "})
    client.get("/api/scholarships", params={"q": f"nowhere{tag} design"})

    rows = db.execute(select(SearchMiss.query, SearchMiss.count)).all()
    assert [tuple(r) for r in rows] == [(f"nowhere{tag} design", 2)]


def test_long_query_is_cut_to_100_characters(db: Session) -> None:
    response = TestClient(app, raise_server_exceptions=False).get("/api/scholarships", params={"q": "x" * 150})
    assert response.status_code == 200
    assert db.scalars(select(SearchMiss.query)).all() == ["x" * 100]


def test_oldest_word_is_dropped_beyond_1000_words(db: Session) -> None:
    old = datetime(2026, 1, 1, tzinfo=UTC)
    db.add_all(
        SearchMiss(query=f"old-{i:04d}", count=1, first_seen_at=old, last_seen_at=old + timedelta(minutes=i))
        for i in range(1000)
    )
    db.flush()

    TestClient(app).get("/api/scholarships", params={"q": f"newest-{uuid4().hex}"})

    queries = set(db.scalars(select(SearchMiss.query)))
    assert len(queries) == 1000
    assert "old-0000" not in queries  # 最舊的被刪掉
    assert "old-0001" in queries


def test_search_still_answers_when_recording_fails(db: Session) -> None:
    # 真的讓寫入失敗：在這個交易裡把表刪掉（PostgreSQL 的 DROP 也能回滾，測試結束表會回來）
    db.execute(text("DROP TABLE search_misses"))
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/scholarships", params={"q": f"nothing-{uuid4().hex}"})

    assert response.status_code == 200
    assert response.json()["rows"] == []


def test_ranking_lists_top_50_words_by_count_for_admin(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = datetime(2026, 12, 1, tzinfo=UTC)
    db.add_all(
        SearchMiss(query=f"word-{i:02d}", count=i + 1, first_seen_at=seen, last_seen_at=seen + timedelta(minutes=i))
        for i in range(60)
    )
    db.flush()
    monkeypatch.setattr(settings, "auth_mode", "local_owner")  # 本機擁有者＝管理員

    response = TestClient(app, raise_server_exceptions=False).get("/api/search-misses")

    assert response.status_code == 200
    ranking = response.json()
    assert len(ranking) == 50
    assert ranking[0] == {"query": "word-59", "count": 60, "last_seen_at": "2026-12-01T00:59:00Z"}
    assert [row["count"] for row in ranking] == list(range(60, 10, -1))


def test_ranking_is_hidden_from_visitors(db: Session) -> None:
    # 和其他工作台 API 一致（ADR-154）：沒登入回 401
    assert TestClient(app, raise_server_exceptions=False).get("/api/search-misses").status_code == 401


def test_open_only_zero_results_counted_when_word_is_nowhere(db: Session) -> None:
    # 列表頁預設帶「只看開放中」（#114）；網站完全沒有這個字的資料，才算搜不到
    word = f"nowhere-{uuid4().hex}"
    TestClient(app).get("/api/scholarships", params={"q": word, "open_only": "true"})
    assert miss_count(db, word) == 1


def test_open_only_zero_results_not_counted_when_word_exists_but_closed(db: Session) -> None:
    # 有這筆獎學金，只是現在沒有開放中的申請期：被「只看開放中」擋掉，不算網站缺資料
    tag = uuid4().hex
    source = Source(name=f"Miss Test Source {tag}", url=f"https://miss-test-{tag}.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    db.add(Scholarship(source_id=source.id, name=f"ClosedGrant-{tag}", countries=["FR"], degrees=["master"],
                       nationality_scope="all", nationalities=[], extracted={}))
    db.flush()

    response = TestClient(app).get("/api/scholarships", params={"q": f"ClosedGrant-{tag}", "open_only": "true"})
    assert response.json()["rows"] == []
    assert db.scalar(select(func.count()).select_from(SearchMiss)) == 0


def add_closed_scholarship(db: Session, name: str, countries: list[str], fields: list[str]) -> None:
    """一筆沒有任何申請期的獎學金：全站找得到，但「只看開放中」時看不到。"""
    tag = uuid4().hex
    source = Source(name=f"Miss Test Source {tag}", url=f"https://miss-test-{tag}.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    db.add(Scholarship(source_id=source.id, name=name, countries=countries, degrees=["master"], fields=fields,
                       nationality_scope="all", nationalities=[], extracted={}))
    db.flush()


def test_country_word_turned_into_filter_still_counts_as_only_query(db: Session) -> None:
    # #112：搜尋字裡的「法國」會變成國家篩選；那是訪客打的字，不是訪客選的篩選，搜不到仍要記原本打的字
    add_closed_scholarship(db, f"FranceGrant-{uuid4().hex}", ["FR"], [])
    word = f"nowhere-{uuid4().hex}"

    response = TestClient(app).get("/api/scholarships", params={"q": f"法國 {word}"})

    assert response.json()["rows"] == []
    assert miss_count(db, f"法國 {word}") == 1


def test_open_only_recheck_understands_chinese_field_words(db: Session) -> None:
    # #112：「設計」會用英文 design 找領域；「只看開放中」拿掉後全站有 design 的獎學金，就不算搜不到
    add_closed_scholarship(db, f"ArtsGrant-{uuid4().hex}", ["FR"], ["Design"])

    response = TestClient(app).get("/api/scholarships", params={"q": "設計", "open_only": "true"})

    assert all("ArtsGrant" not in row["name"] for row in response.json()["rows"])
    assert miss_count(db, "設計") is None
