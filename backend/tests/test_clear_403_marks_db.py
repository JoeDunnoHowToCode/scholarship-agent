"""清掉 403 標記讓來源重新檢查（issue #176）：真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.orm import Session

from app.features.pipeline.jobs import due_source_ids
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal
from scripts import clear_403_marks

NOW = datetime(2026, 12, 25, tzinfo=UTC)


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add(session: Session, name: str, reason: str) -> Source:
    source = Source(name=name, url=f"https://{name}.example/", kind=SourceKind.UNIVERSITY, manual_reason=reason,
                    retry_on=date(2027, 1, 24) if reason == "403" else None, last_checked_at=NOW)
    session.add(source)
    session.flush()
    return source


def test_listing_is_the_default_and_writes_nothing(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    source = add(session, "test-403", "403")
    clear_403_marks.run(session, [])
    assert f"{source.id}\ttest-403" in capsys.readouterr().out
    session.refresh(source)
    assert (source.manual_reason, source.retry_on, source.last_checked_at) == ("403", date(2027, 1, 24), NOW)


def test_apply_makes_only_403_sources_due_again_today(session: Session) -> None:
    refused, human_check = add(session, "test-403", "403"), add(session, "test-captcha", "captcha")
    clear_403_marks.run(session, ["--apply"])
    session.refresh(human_check)
    due = due_source_ids(session, NOW.date())
    assert (refused.id in due, human_check.id in due) == (True, False)
    assert human_check.manual_reason == "captcha"  # 真人驗證照舊等人工
