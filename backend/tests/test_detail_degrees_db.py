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


def test_detail_degrees_without_any_degree_in_the_quote_show_all_without_warning(session: Session) -> None:
    # 使用者選 A：證據句完全沒提學位時，訪客照樣看到學位、不提示；工作台仍有警告
    row = add(session, ["master"], "The GSS offers need‑assessed awards to support study at LSE.")

    visitor = api.read_scholarship(row.id, session)
    owner = api.read_scholarship(row.id, session, OWNER)

    assert (visitor.degrees, visitor.degrees_check) == (["master"], None)
    assert (owner.degrees, owner.degrees_check) == (["master"], "degree_not_in_quote")


def test_detail_category_issues_are_only_for_the_workbench(session: Session) -> None:
    # id 7：類別的「待確認」是給管理員核對用的，訪客看不懂也不能處理（issue #132）
    row = add(session, ["master"], "SPOT offers you the unique opportunity to become pioneers of social change")
    name = "Neighbourhood, Development and International Cooperation Instrument – Global Europe (NDICI) Scholarships"
    issues = ["name_too_long", "degree_not_in_quote:master"]
    row.extracted = {
        **row.extracted,
        "categories": [{"name": name, "quota": 5, "degrees": ["master"]}, {"name": "EMJM", "degrees": ["master"]}],
        "verification": {**row.extracted["verification"], "categories": {name: issues}},
    }
    session.flush()

    visitor = api.read_scholarship(row.id, session)
    owner = api.read_scholarship(row.id, session, OWNER)

    assert [(c.name, c.quota, c.issues) for c in visitor.categories] == [(name, 5, []), ("EMJM", None, [])]
    assert [c.issues for c in owner.categories] == [issues, []]
