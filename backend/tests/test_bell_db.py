"""更新鈴鐺（階段 4）HTTP API 與資料庫整合測試：交易結束即回滾，不污染資料庫。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.features.auth.deps import AuthUser, optional_user
from app.features.scholarships.models import Change, Scholarship
from app.features.sources.models import Source, SourceKind
from app.main import app
from app.shared.db import SessionLocal, get_session


class NoCommit:
    """把 API 裡的 commit 轉成 flush，讓測試結束時能整筆交易回滾。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def commit(self) -> None:
        self.session.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.session, name)


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    app.dependency_overrides[get_session] = lambda: NoCommit(session)
    app.dependency_overrides[optional_user] = lambda: AuthUser(id=1, email="owner@example.com", role="admin")
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.rollback()
        session.close()


client = TestClient(app)


def _create_scholarship(session: Session, name: str, changes_seen_at: datetime | None) -> Scholarship:
    source = Source(
        name=f"Bell Source {name}",
        url=f"https://bell-test-{uuid4().hex}.example/",
        kind=SourceKind.UNIVERSITY,
    )
    session.add(source)
    session.flush()
    scholarship = Scholarship(
        source_id=source.id,
        name=name,
        countries=["FR"],
        degrees=["master"],
        nationality_scope="all",
        nationalities=[],
        extracted={},
    )
    session.add(scholarship)
    session.flush()
    session.execute(
        text("UPDATE scholarships SET changes_seen_at = :seen_at WHERE id = :id"),
        {"seen_at": changes_seen_at, "id": scholarship.id},
    )
    return scholarship


def test_unseen_notified_change_lights_bell_on_list_and_detail(db: Session) -> None:
    seen_at = datetime(2026, 12, 10, tzinfo=UTC)
    row = _create_scholarship(db, f"Bell Unseen {uuid4().hex}", seen_at)
    db.add_all(
        [
            Change(
                scholarship_id=row.id,
                field="degrees",
                old_value=["bachelor"],
                new_value=["master"],
                changed_at=datetime(2026, 12, 1, tzinfo=UTC),
            ),
            Change(
                scholarship_id=row.id,
                field="degrees",
                old_value=["master"],
                new_value=["master", "phd"],
                changed_at=datetime(2026, 12, 12, tzinfo=UTC),
            ),
        ]
    )
    db.flush()

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    list_item = next(item for item in listed.json()["rows"] if item["id"] == row.id)
    assert list_item.get("has_unseen_changes") is True

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body.get("has_unseen_changes") is True
    assert [c.get("unseen") for c in body["changes"]] == [True, False]


def test_non_notified_or_past_deadline_changes_do_not_light_bell(db: Session) -> None:
    seen_at = datetime(2026, 12, 10, tzinfo=UTC)
    row = _create_scholarship(db, f"Bell Noise {uuid4().hex}", seen_at)
    db.add_all(
        [
            Change(
                scholarship_id=row.id,
                field="amount",
                old_value="EUR 1,000 per month",
                new_value="EUR 1,400 per month",
                changed_at=datetime(2026, 12, 12, tzinfo=UTC),
            ),
            Change(
                scholarship_id=row.id,
                field="windows",
                old_value=[{"closes_year": 2025, "closes_month": 1, "closes_day": 10}],
                new_value=[{"closes_year": 2025, "closes_month": 1, "closes_day": 20}],
                changed_at=datetime(2026, 12, 12, tzinfo=UTC),
            ),
        ]
    )
    db.flush()

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    list_item = next(item for item in listed.json()["rows"] if item["id"] == row.id)
    assert list_item.get("has_unseen_changes") is False

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body.get("has_unseen_changes") is False
    assert body["changes"] == []


def test_null_changes_seen_at_treats_existing_notified_change_as_unseen(db: Session) -> None:
    row = _create_scholarship(db, f"Bell Null Seen {uuid4().hex}", None)
    db.add(
        Change(
            scholarship_id=row.id,
            field="nationality_scope",
            old_value="all",
            new_value="listed",
            changed_at=datetime(2026, 12, 12, tzinfo=UTC),
        )
    )
    db.flush()

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    list_item = next(item for item in listed.json()["rows"] if item["id"] == row.id)
    assert list_item.get("has_unseen_changes") is True

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body.get("has_unseen_changes") is True
    assert [c.get("unseen") for c in body["changes"]] == [True]


def test_mark_changes_seen_turns_off_bell(db: Session) -> None:
    row = _create_scholarship(db, f"Bell Seen {uuid4().hex}", None)
    db.add(
        Change(
            scholarship_id=row.id,
            field="degrees",
            old_value=["master"],
            new_value=["master", "phd"],
            changed_at=datetime.now(UTC) - timedelta(seconds=10),
        )
    )
    db.flush()

    marked = client.post(f"/api/scholarships/{row.id}/seen")
    assert marked.status_code == 200
    assert marked.json()["seen_at"]

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    list_item = next(item for item in listed.json()["rows"] if item["id"] == row.id)
    assert list_item["has_unseen_changes"] is False

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["has_unseen_changes"] is False
    assert all(c["unseen"] is False for c in body["changes"])

    # 標記已讀後若又出現更晚的實質變更，鈴鐺應重新亮起
    db.add(
        Change(
            scholarship_id=row.id,
            field="nationalities",
            old_value=["TW"],
            new_value=["TW", "JP"],
            changed_at=datetime.now(UTC) + timedelta(seconds=5),
        )
    )
    db.flush()

    re_listed = client.get("/api/scholarships")
    re_item = next(item for item in re_listed.json()["rows"] if item["id"] == row.id)
    assert re_item["has_unseen_changes"] is True


def test_mark_changes_seen_returns_404_for_missing_scholarship(db: Session) -> None:
    res = client.post("/api/scholarships/999999999/seen")
    assert res.status_code == 404

