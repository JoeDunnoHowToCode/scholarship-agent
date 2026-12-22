"""人工找官網的名單寫進資料庫（issue #138）。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships import leads
from app.features.sources.models import Source, SourceKind, SourceStatus
from app.shared.db import SessionLocal

HEADER = "source_id,page_url,name,link_url,official_url,result,kind,country,reason\n"
NEW = "https://www.test-leads.ac.uk/new-award"
REJECTED = "https://www.test-leads.ac.uk/rejected-award"


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def csv_file(tmp_path: Path) -> Path:
    page = "https://www.test-leads.ac.uk/fees"
    path = tmp_path / "leads.csv"
    path.write_text(
        HEADER
        + f"1,{page},Test New Award,{NEW},{NEW},added,university,United Kingdom,同校子頁\n"
        + f"1,{page},Test Rejected Award,{REJECTED},{REJECTED},added,university,United Kingdom,以前排除過\n"
        + f"1,{page},Test Closed Award,{page}/x,{page}/x,not_eligible,,,只給英國人\n",
        encoding="utf-8",
    )
    return path


def lead_sources(session: Session) -> list[Source]:
    return list(session.scalars(select(Source).where(Source.url.like("https://www.test-leads.ac.uk/%")).order_by(Source.url)))


def test_add_writes_only_added_rows_and_can_rerun(session: Session, csv_file: Path) -> None:
    rows = leads.read(csv_file)
    # 以前排除過的來源，網址只差結尾的 /：不能重新核准，也不能再加一筆
    session.add(Source(name="Old", url=REJECTED + "/", kind=SourceKind.UNIVERSITY, status=SourceStatus.REJECTED, enabled=False))
    session.flush()

    leads.add(session, rows)
    leads.add(session, rows)

    new, old = lead_sources(session)
    assert (new.url, new.name, new.discovery, new.status, new.country) == (NEW, "Test New Award", "lead", "approved", "United Kingdom")
    assert (old.name, old.status, old.enabled) == ("Old", "rejected", False)
