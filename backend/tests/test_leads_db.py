"""人工找官網的名單寫進資料庫（issue #138）。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships import leads
from app.features.scholarships.models import Scholarship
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


def test_dry_run_reports_count_and_cost_without_writing(session: Session, csv_file: Path) -> None:
    with csv_file.open("a", encoding="utf-8") as file:
        pdf = "https://www.test-leads.ac.uk/rules.PDF"
        file.write(f"1,https://www.test-leads.ac.uk/fees,Test Pdf Award,{pdf},{pdf},added,university,United Kingdom,簡章\n")

    lines = leads.run(session, leads.read(csv_file), dry_run=True)

    assert lead_sources(session) == []
    # 一般網頁 2 個 × 0.41 ＋ PDF 1 個 × 6.21
    assert "要新增 3 個來源" in lines[0]
    assert "NT$7.03" in lines[1]


def test_missing_lists_mentions_not_in_the_list_yet(session: Session, csv_file: Path) -> None:
    source = Source(name="Test leads page", url="https://www.test-leads.ac.uk/fees", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    mentions = [{"name": n} for n in ("Test New Award", "Test Unseen Award", "Test Archived Award")]
    session.add_all([
        Scholarship(name="Main", source_id=source.id, key="main", extracted={"other_scholarships": mentions}),
        # 封存卡的提及不處理（計畫「範圍外」）
        Scholarship(name="Test Archived Award", source_id=source.id, key="testarchivedaward", status="archived", extracted={}),
        # 線索卡：在別人的網頁上看到的
        Scholarship(name="Test Lead Card", source_id=source.id, key="testleadcard", off_site=True, extracted={}),
    ])
    session.flush()
    listed = [replace(lead, source_id=source.id) for lead in leads.read(csv_file)]

    found = [name for url, name in leads.missing(session, listed) if url == source.url]

    assert found == ["Test Lead Card", "Test Unseen Award"]
