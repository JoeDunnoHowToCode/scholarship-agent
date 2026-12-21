"""詳細頁的學位與學位警告（issue #120）：訪客只看有證據的學位、不看警告；工作台照舊。
真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from app.features.auth.deps import AuthUser
from app.features.scholarships import api
from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal

OWNER = AuthUser(id=1, email="owner@example.com", role="admin")


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add(session: Session, degrees: list[str], evidence: str) -> Scholarship:
    row = Scholarship(
        name="Test detail degrees", countries=["GB"], degrees=degrees, nationality_scope="all", nationalities=[],
        extracted={"degrees_evidence": evidence, "verification": {"degrees": "degree_not_in_quote"}},
    )
    session.add(row)
    session.flush()
    return row


def test_detail_degrees_visitor_sees_only_degrees_with_evidence(session: Session) -> None:
    # 真實證據句：碩士學程被 AI 多標了博士與 other
    row = add(session, ["master", "other", "phd"], "The two-year MSc programme in European Environmental Economics")

    visitor = api.read_scholarship(row.id, session)
    owner = api.read_scholarship(row.id, session, OWNER)

    assert (visitor.degrees, visitor.degrees_check) == (["master", "other"], None)
    assert (owner.degrees, owner.degrees_check) == (["master", "other", "phd"], "degree_not_in_quote")
