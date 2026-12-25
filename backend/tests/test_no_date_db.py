"""申請方式存進資料表；每天的 refresh 寫下沒有申請期的原因（ADR-119）。真的資料庫，交易裡跑完就復原。"""

from datetime import UTC, datetime
from pathlib import Path

from app.features.scholarships.cycles import refresh
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind, SourceStatus
from app.shared.db import SessionLocal

NOW = datetime.now(UTC)


def test_refresh_records_why_a_scholarship_has_no_application_period() -> None:
    session = SessionLocal()
    try:
        source = Source(name="Test no date", url="https://test-no-date.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        row = Scholarship(name="Test automatic bursary", source_id=source.id,
                          extracted={"how_to_apply": "automatic", "windows": []})
        session.add(row)
        session.flush()
        refresh(session, NOW)
        assert row.no_date_reason == "no_application"
    finally:
        session.rollback()
        session.close()


def test_the_extraction_stores_how_to_apply(tmp_path: Path) -> None:
    from app.features.scholarships.extract import extract_source
    from app.features.scholarships.models import main_of
    from app.features.sources.models import Snapshot
    from tests.test_extract_build import DRAFT, FakeLLM

    quote = "There is no need to apply. You will automatically receive the scholarship"
    page = tmp_path / "page.html"
    page.write_text(f"<html><body><p>{quote}.</p></body></html>", encoding="utf-8")
    session = SessionLocal()
    try:
        source = Source(name="Test how to apply", url="https://test-how-to-apply.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=NOW, seen_at=NOW, content_hash="6" * 64,
                             file_path=str(page), http_status=200, etag=None, last_modified=None))
        session.flush()
        draft = DRAFT.model_copy(update={"how_to_apply": "automatic", "how_to_apply_evidence": quote})
        extract_source(session, FakeLLM(draft), source)  # type: ignore[arg-type]
        assert session.scalars(main_of(source.id)).one().how_to_apply == "automatic"
    finally:
        session.rollback()
        session.close()


def test_a_closed_scholarship_round_is_not_open_because_self_funded_admission_is() -> None:
    # issue #170 第 5 條（#158）：獎學金 12/1 截止了，自費生的入學申請還開著
    from datetime import timedelta

    from app.features.scholarships import api
    from app.features.scholarships.models import Cycle

    session = SessionLocal()
    try:
        source = Source(name="Test closed round", url="https://test-closed-round.example/", kind=SourceKind.UNIVERSITY,
                        status=SourceStatus.APPROVED)
        session.add(source)
        session.flush()
        row = Scholarship(name="Test closed round", source_id=source.id, extracted={"windows": [], "verification": {}})
        session.add(row)
        session.flush()
        for days, funding in ((-20, "scholarship"), (90, "self_funded")):
            session.add(Cycle(scholarship_id=row.id, closes_at=NOW + timedelta(days=days), status="open", funding=funding,
                              verification="supported"))
        session.flush()
        session.expire_all()
        refresh(session, NOW)
        session.flush()

        detail = api.read_scholarship(row.id, session)
        assert (detail.deadline_line, detail.no_date_text) == (None, "這一屆已截止")
        assert "自費入學開放中" in detail.cycles[1].description  # 自費的照樣列出，但寫清楚
        listed = next(r for r in api.list_scholarships(session).rows if r.id == row.id)
        assert (listed.no_date_text, listed.next_deadline) == ("這一屆已截止", None)
        assert row.id not in [r.id for r in api.list_scholarships(session, open_only=True).rows]
    finally:
        session.rollback()
        session.close()
