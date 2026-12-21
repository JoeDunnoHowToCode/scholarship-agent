"""「官網沒寫年份，年份是推算的」只給工作台看（issue #120）；Telegram 照舊（test_notification_rules）。
真的資料庫，交易裡跑完就復原。"""

from datetime import UTC, datetime, timedelta

from app.features.auth.deps import AuthUser
from app.features.scholarships import api
from app.features.scholarships.models import Cycle, Scholarship
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal

OWNER = AuthUser(id=1, email="owner@example.com", role="admin")
NOTE = "年份是推算的"


def test_year_inferred_note_is_for_the_workbench_only() -> None:
    session = SessionLocal()
    try:
        source = Source(name="Test year inferred", url="https://test-year-inferred.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        row = Scholarship(
            name="Test year inferred", source_id=source.id, countries=["FR"], degrees=["master"],
            nationality_scope="all", nationalities=[], extracted={"verification": {}},
        )
        session.add(row)
        session.flush()
        session.add(Cycle(
            scholarship_id=row.id, closes_at=datetime.now(UTC) + timedelta(days=60), timezone=None,
            timezone_assumed=False, status="open", estimated=False, verification="year_inferred",
            nationality_scope="all", nationalities=[], funding="any",
        ))
        session.flush()
        session.expire_all()

        visitor = api.read_scholarship(row.id, session)
        owner = api.read_scholarship(row.id, session, OWNER)
        listed = next(r for r in api.list_scholarships(session).rows if r.id == row.id)

        assert visitor.deadline_line and NOTE not in visitor.deadline_line
        assert NOTE not in visitor.cycles[0].description
        assert listed.deadline_line and NOTE not in listed.deadline_line
        assert owner.deadline_line and NOTE in owner.deadline_line
        assert NOTE in owner.cycles[0].description
    finally:
        session.rollback()
        session.close()
