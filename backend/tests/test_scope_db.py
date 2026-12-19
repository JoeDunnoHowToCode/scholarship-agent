"""「綁在哪」寫進資料庫（issue #108）。真的資料庫，交易裡跑完就復原。"""

from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.features.scholarships.scope import fill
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
