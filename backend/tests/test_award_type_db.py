"""列表與詳細頁回傳 award_type（issue #164）：入學後才能申請、學費折扣。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships.api import list_scholarships, read_scholarship
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal


@pytest.fixture
def session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
        session.rollback()


def shown_award_types(session: Session, extracted: dict[str, Any]) -> tuple[str | None, str | None]:
    """存一筆獎學金，回傳（列表的 award_type, 詳細頁的 award_type）。"""
    source = Source(name="Test award type", url=f"https://test-award-type-{uuid4()}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()  # 列表只列有來源的獎學金
    row = Scholarship(name="Test award type", countries=["FR"], degrees=["master"], nationality_scope="all",
                      nationalities=[], source_id=source.id, extracted=extracted)
    session.add(row)
    session.flush()
    card = next(r for r in list_scholarships(session).rows if r.id == row.id)
    return card.award_type, read_scholarship(row.id, session).award_type


def manual(value: str) -> dict[str, Any]:
    return {"manual": {"award_type": {"value": value, "evidence": [], "at": "2026-12-23"}}}


def test_award_type_is_shown_in_list_and_detail(session: Session) -> None:
    assert shown_award_types(session, manual("after_enrolment")) == ("after_enrolment", "after_enrolment")
    assert shown_award_types(session, manual("discount")) == ("discount", "discount")


def test_award_type_is_none_without_a_mark(session: Session) -> None:
    assert shown_award_types(session, {}) == (None, None)
    # 人工改過別的欄位，但沒有標類型
    assert shown_award_types(session, {"manual": {"name": {"value": "X", "evidence": [], "at": "2026-12-23"}}}) == (None, None)


def test_unknown_award_type_counts_as_no_mark(session: Session) -> None:
    # 一筆資料寫錯，不能讓整個列表打不開
    assert shown_award_types(session, manual("something_else")) == (None, None)
