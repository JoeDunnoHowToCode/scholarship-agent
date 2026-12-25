"""台灣學生不能申請的獎學金不顯示給訪客（issue #174）。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.auth.deps import AuthUser
from app.features.scholarships.api import list_scholarships, read_scholarship
from app.features.scholarships.cycles import refresh
from app.features.scholarships.extract import extract_source
from app.features.scholarships.models import Cycle, Scholarship, ScholarshipStatus
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import DRAFT, FakeLLM
from tests.test_manual_fields_db import PAGE, add_page

NOW = datetime.now(UTC)
OWNER = AuthUser(id=1, email="owner@example.com", role="admin")


@pytest.fixture
def session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
        session.rollback()


def add(session: Session, scope: str, codes: list[str], **fields: Any) -> Scholarship:
    """一筆使用中的獎學金：剛重抽完、還沒跑每日 refresh 的樣子。"""
    source = Source(name="Test hide", url=f"https://test-hide-{uuid4()}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    row = Scholarship(**{"name": "Test hide", "source_id": source.id, "nationality_scope": scope,
                         "nationalities": codes, "extracted": {}, **fields})
    session.add(row)
    session.flush()
    return row


def test_visitor_list_leaves_out_what_taiwanese_students_cannot_apply_for(session: Session) -> None:
    only_kz = add(session, "listed", ["KZ"])
    not_tw = add(session, "excluded", ["TW"])
    with_tw = add(session, "listed", ["KZ", "TW"])
    unknown = add(session, "unclear", [])
    unnamed = add(session, "listed", [])  # 有限制，但不知道是哪些國家：不猜，照常顯示
    ours = {row.id for row in (only_kz, not_tw, with_tw, unknown, unnamed)}

    def shown(**options: Any) -> set[int]:
        return {row.id for row in list_scholarships(session, **options).rows} & ours

    assert shown() == {with_tw.id, unknown.id, unnamed.id}
    assert shown(archived=True) == {with_tw.id, unknown.id, unnamed.id}  # 勾「顯示已封存」也不出現
    assert shown(user=OWNER) == ours  # 工作台照舊全部看得到


def test_visitor_list_does_not_count_hidden_ones_in_the_way_out(session: Session) -> None:
    # 兩個條件加起來 0 筆時會寫「可以去某國的有 N 筆」；藏起來的不能算進去，不然點過去是空的
    add(session, "listed", ["KZ"], countries=["ZZ"], degrees=["master"])
    found = list_scholarships(session, country="ZZ", degree="phd")
    assert "country" not in [way.kind for way in found.alternatives]


def test_visitor_detail_page_of_a_hidden_one_is_not_found(session: Session) -> None:
    hidden = add(session, "listed", ["KZ"])
    with pytest.raises(HTTPException) as error:
        read_scholarship(hidden.id, session)
    assert error.value.status_code == 404
    assert read_scholarship(hidden.id, session, OWNER).id == hidden.id  # 工作台照舊打得開


def test_visitor_detail_page_does_not_link_to_hidden_ones(session: Session) -> None:
    shown = add(session, "all", [], tie="programme")
    hidden = add(session, "listed", ["KZ"], tie="programme", source_id=shown.source_id, key="other")
    assert read_scholarship(shown.id, session).siblings == []
    assert [s.id for s in read_scholarship(shown.id, session, OWNER).siblings] == [hidden.id]


def test_refresh_archives_a_hidden_one_until_taiwan_is_on_the_list(session: Session) -> None:
    row = add(session, "listed", ["KZ"])
    session.add(Cycle(scholarship_id=row.id, closes_at=NOW + timedelta(days=60), status="open"))
    session.flush()
    session.refresh(row)

    refresh(session, NOW)
    assert row.status == ScholarshipStatus.ARCHIVED
    refresh(session, NOW)  # 申請期還開著，隔天也不喚回
    assert row.status == ScholarshipStatus.ARCHIVED

    row.nationalities = ["KZ", "TW"]  # 官網名單加入台灣
    refresh(session, NOW)
    assert row.status == ScholarshipStatus.ACTIVE


def test_refresh_keeps_one_with_an_unknown_nationality(session: Session) -> None:
    row = add(session, "unclear", [])
    refresh(session, NOW)
    assert row.status == ScholarshipStatus.ACTIVE


def test_a_new_extraction_brings_back_one_without_any_cycle(session: Session, tmp_path: Path) -> None:
    # 隨時可申請、日期還沒公布的沒有申請期，每日更新不會喚回；官網名單加入台灣時，要由重抽放回來
    source = Source(name="Test hide", url="https://test-hide-again.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    add_page(session, tmp_path, source, PAGE, "a")
    only_kz = DRAFT.model_copy(update={"nationality_scope": "listed", "nationalities": ["KZ"]})

    def after_a_day(draft: Any) -> ScholarshipStatus:
        extract_source(session, FakeLLM(draft), source, force=True)  # type: ignore[arg-type]
        refresh(session, NOW)
        return session.scalars(select(Scholarship).where(Scholarship.source_id == source.id)).one().status

    assert after_a_day(only_kz) == ScholarshipStatus.ARCHIVED
    assert after_a_day(only_kz) == ScholarshipStatus.ARCHIVED  # 重抽後名單沒變：仍然藏著
    assert after_a_day(DRAFT) == ScholarshipStatus.ACTIVE
