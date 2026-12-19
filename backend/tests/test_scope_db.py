"""「綁在哪」寫進資料庫（issue #108）。真的資料庫，交易裡跑完就復原。"""

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.features.scholarships.scope import fill, set_tie
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal


def school_source(session: Session) -> Source:
    source = Source(name="Test scope school", url="https://www.test-scope.ac.uk/fees", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    return source


def scholarship(source_id: int, key: str, name: str, provider: str, tie: str | None = None) -> Scholarship:
    return Scholarship(name=name, provider=provider, source_id=source_id, key=key, tie=tie, extracted={})


def test_fill_judges_only_cards_without_a_tie() -> None:
    session = SessionLocal()
    try:
        source = school_source(session)
        main = scholarship(source.id, "main", "Test Scope Excellence Scholarship", "University of Test Scope")
        lead = scholarship(source.id, "azizfoundation", "Aziz Foundation scholarships", "Aziz Foundation")
        # 使用者手動決定過的：規則不能覆寫
        manual = scholarship(source.id, "fulbright", "Fulbright-Test Scope Award", "University of Test Scope", tie="school")
        session.add_all([main, lead, manual])
        session.flush()
        fill(session)
        assert (main.tie, main.off_site) == ("school", False)
        assert (lead.tie, lead.off_site) == ("portable", True)
        assert (manual.tie, manual.off_site) == ("school", False)
    finally:
        session.rollback()
        session.close()


def test_set_tie_records_the_user_choice() -> None:
    # 使用者在「不確定」清單選的：綁學校＝學校頁就是真正來源（決定 5 合辦）；跟人走＝學校頁只是線索
    session = SessionLocal()
    try:
        source = school_source(session)
        joint = scholarship(source.id, "fulbrightaward", "Fulbright-Test Scope Award", "University of Test Scope")
        lead = scholarship(source.id, "azizfoundation", "Aziz Foundation Scholarship", "University of Test Scope")
        session.add_all([joint, lead])
        session.flush()
        set_tie(session, joint.id, "school")
        set_tie(session, lead.id, "portable")
        assert (joint.tie, joint.off_site) == ("school", False)
        assert (lead.tie, lead.off_site) == ("portable", True)
        with pytest.raises(ValueError):
            set_tie(session, joint.id, "maybe")  # 只接受 4 個值
    finally:
        session.rollback()
        session.close()
