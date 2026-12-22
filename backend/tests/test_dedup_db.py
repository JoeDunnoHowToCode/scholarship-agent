"""去重寫進資料庫（issue #128）。真的資料庫，交易裡跑完就復原。"""

from sqlalchemy.orm import Session

from app.features.scholarships import dedup
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal


def source(session: Session, url: str) -> Source:
    row = Source(name=f"Test dedup {url}", url=url, kind=SourceKind.UNIVERSITY)
    session.add(row)
    session.flush()
    return row


def card(source_id: int, key: str, name: str, tie: str, **fields: object) -> Scholarship:
    return Scholarship(name=name, provider="Test Dedup University", source_id=source_id, key=key, tie=tie,
                       extracted={"deadline": "2027-01-15"}, **fields)


def test_mark_uses_tie_source_and_school_domain_and_is_stable() -> None:
    session = SessionLocal()
    try:
        programme = source(session, "https://test-dedup-programme.eu/")
        main = card(programme.id, "main", "Test Dedup EMJM Scholarship", "programme")
        # 分身：都沒金額、截止日相同（截止日從 extracted 讀）
        twin = card(programme.id, "testdeduptwin", "Test Dedup Erasmus Mundus Scholarship", "programme")
        # 同一所學校（網域組 test-dedup.ac.uk）的兩個網頁，提供者＋名稱相同 → 重複
        a = source(session, "https://www.test-dedup.ac.uk/fees")
        b = source(session, "https://study.test-dedup.ac.uk/funding")
        # 另一所學校同名的獎學金 → 不重複
        c = source(session, "https://www.other-test-dedup.ac.uk/fees")
        school_a = card(a.id, "main", "Test Dedup Excellence Award", "school")
        school_b = card(b.id, "main", "Test Dedup Excellence Award", "school")
        school_c = card(c.id, "main", "Test Dedup Excellence Award", "school")
        session.add_all([main, twin, school_a, school_b, school_c])
        session.flush()

        first = dedup.mark(session)
        assert twin.duplicate_of == main.id
        assert school_b.duplicate_of == school_a.id
        assert school_c.duplicate_of is None
        # 每天整批重算（pipeline/jobs.py）：再跑一次結果不變
        assert dedup.mark(session) == first
    finally:
        session.rollback()
        session.close()
