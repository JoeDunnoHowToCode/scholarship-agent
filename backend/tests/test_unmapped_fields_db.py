"""還沒分類的領域寫法（#134）：對照表認不得的寫法列給管理員看，才知道要補哪些。

真的資料庫：外包一層交易，測試結束整筆回滾，不污染開發資料庫。
"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind
from app.main import app
from app.shared.db import engine, get_session
from app.shared.settings import settings

URL = "/api/field-tags/unmapped"


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    # 預設當訪客：google 模式、沒帶登入 Cookie
    monkeypatch.setattr(settings, "auth_mode", "google")
    monkeypatch.delenv("VERCEL", raising=False)
    connection = engine.connect()
    outside = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_session] = lambda: session
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        outside.rollback()
        connection.close()


def add(session: Session, fields: list[str]) -> None:
    tag = uuid4().hex
    source = Source(name=f"Unmapped {tag}", url=f"https://unmapped-{tag}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    session.add(Scholarship(source_id=source.id, name=f"Unmapped {tag}", countries=["FR"], degrees=["master"], fields=fields,
                            nationality_scope="all", nationalities=[], extracted={}))
    session.flush()


def test_unmapped_writings_are_listed_with_counts_for_admin(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "local_owner")  # 本機擁有者＝管理員
    # 大小寫不同算同一個寫法；同一筆寫兩次只算一筆
    add(db, ["Zqxology", "zqxology", "AI"])
    add(db, ["ZQXOLOGY", "Research"])

    response = TestClient(app).get(URL)

    assert response.status_code == 200
    counts = {row["writing"]: row["count"] for row in response.json()}
    assert counts["zqxology"] == 2
    # 有分類的（AI）、看過決定不分類的（Research）都不用補
    assert not {"ai", "research"} & set(counts)
    assert [row["count"] for row in response.json()] == sorted(counts.values(), reverse=True)  # 出現最多的先補


def test_unmapped_writings_are_hidden_from_visitors(db: Session) -> None:
    response = TestClient(app).get(URL)
    assert response.status_code == 401
    assert "writing" not in response.text
