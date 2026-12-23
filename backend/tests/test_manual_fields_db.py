"""人工修正的欄位在重抽後保留（issue #162）。真的資料庫，交易裡跑完就復原；假的 AI。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships.extract import extract_source
from app.features.scholarships.models import Cycle, Scholarship
from app.features.scholarships.schemas import ScholarshipDraft
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import DRAFT, FakeLLM

DEADLINE = "Scholarship applications close on 15 January 2099."
TUITION = "Self-funded students pay a tuition fee of 9,000 EUR."
GRANT = "Scholars receive 1,400 EUR per month."
PAGE = (
    "<html><body><h1>Test Global Scholarship</h1>"
    "<p>The scholarship is for Master's programmes and covers tuition fees.</p>"
    f"<p>Open to all nationalities.</p><p>{DEADLINE}</p><p>{TUITION}</p><p>{GRANT}</p></body></html>"
)


def window(month: int, day: int, evidence: str) -> dict[str, Any]:
    return {
        "label": None, "intake": None, "opens_year": None, "opens_month": None, "opens_day": None,
        "closes_year": 2099, "closes_month": month, "closes_day": day, "closes_time": None, "timezone": "Europe/Paris",
        "nationality_scope": "all", "nationalities": [], "funding": "scholarship", "evidence": evidence,
    }


def money(value: float, evidence: str) -> dict[str, Any]:
    return {"value": value, "currency": "EUR", "period": "month", "kind": "living_allowance", "applies_to": None,
            "evidence": evidence}


# AI 抽錯的樣子：截止日寫成 6 月、把學費當成補助
WRONG = ScholarshipDraft.model_validate({
    **DRAFT.model_dump(), "windows": [window(6, 15, DEADLINE)], "amounts": [money(9000, TUITION)],
})
MANUAL = {
    "windows": {"value": [window(1, 15, DEADLINE)], "evidence": [DEADLINE], "at": "2026-12-23"},
    "amounts": {"value": [money(1400, GRANT)], "evidence": [GRANT], "at": "2026-12-23"},
    "nationality": {"value": {"nationality_scope": "listed", "nationalities": ["TW"]},
                    "evidence": ["Open to all nationalities."], "at": "2026-12-23"},
}


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add_page(session: Session, tmp_path: Path, source: Source, html: str, digest: str) -> None:
    path = tmp_path / f"{digest}.html"
    path.write_text(html, encoding="utf-8")
    now = datetime.now(UTC)
    session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=now, seen_at=now, content_hash=digest * 64,
                         file_path=str(path), http_status=200, etag=None, last_modified=None))
    session.flush()


def corrected(session: Session, tmp_path: Path, manual: dict[str, Any]) -> tuple[Source, Scholarship]:
    """抽過一次（AI 抽錯）、而且已經記了人工修正的獎學金。"""
    source = Source(name="Test manual", url="https://test-manual.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    add_page(session, tmp_path, source, PAGE, "a")
    extract_source(session, FakeLLM(WRONG), source)  # type: ignore[arg-type]
    row = session.scalars(select(Scholarship).where(Scholarship.source_id == source.id)).one()
    row.extracted = {**row.extracted, "manual": manual}
    session.flush()
    return source, row


def closing_dates(session: Session, row: Scholarship) -> list[str]:
    cycles = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)).all()
    return [f"{c.closes_at:%Y-%m-%d}" for c in cycles]


def test_a_corrected_field_survives_the_next_extraction(session: Session, tmp_path: Path) -> None:
    source, row = corrected(session, tmp_path, MANUAL)
    assert closing_dates(session, row) == ["2099-06-15"]

    extract_source(session, FakeLLM(WRONG), source, force=True)  # type: ignore[arg-type]

    # 抽取結果、資料表欄位、申請期和核對狀態都由人工值產生
    assert closing_dates(session, row) == ["2099-01-15"]
    assert row.extracted["deadline"] == "2099-01-15"
    assert row.amount == "每月 1,400 EUR（生活津貼）"
    assert (row.nationality_scope, row.nationalities) == ("listed", ["TW"])
    assert row.extracted["nationality_evidence"] == "Open to all nationalities."
    verification = row.extracted["verification"]
    assert (verification["deadlines"], verification["amounts"], verification["nationality"]) == (
        ["supported"], ["supported"], "supported")
    assert row.extracted["manual"] == MANUAL
