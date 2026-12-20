"""記錄訪客搜不到的字（issue #118）。

真的資料庫：每個測試在一個交易裡跑，結束時整筆回滾，不污染開發資料庫。
API 的 commit 換成 flush（NoCommit），所以寫入只在這個交易裡看得到。
"""

from collections.abc import Iterator
from typing import Any, Self
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.features.search_misses.models import SearchMiss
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
