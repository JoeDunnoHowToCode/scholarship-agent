"""網頁變了之後要不要請 AI 重抽（docs/change-update-plan.md）。真的資料庫，交易裡跑完就復原。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.features.scholarships.extract import extract_source
from app.features.scholarships.models import MAIN_KEY, Scholarship
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import FakeLLM

# 兩段都有獎學金的關鍵字（ADR-079 的指紋會把它們都算進去）
SCHOLARSHIP = "<h2>Scholarships</h2><p>The scholarship is for Master's programmes and covers tuition fees.</p>"
APPLY = "<h2>How to apply</h2><p>Open to all nationalities. Apply by 12 February 2027.</p>"
PAGE = "<html><body><h1>Test Global Scholarship</h1>{}</body></html>"


def add_snapshot(session: Session, source: Source, tmp_path: Path, html: str, digest: str, at: datetime) -> None:
    path = tmp_path / f"{digest[:8]}.html"
    path.write_text(html, encoding="utf-8")
    session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=at, seen_at=at,
                         content_hash=digest, file_path=str(path), http_status=200, etag=None, last_modified=None))
    session.flush()


def test_no_real_change_moved_section_does_not_call_the_ai(tmp_path: Path) -> None:
    # 網站把「申請方式」那段搬到最前面：整頁雜湊變了、相關段落的順序也變了，但文字一個字都沒改
    session = SessionLocal()
    try:
        source = Source(name="Test patch", url="https://test-patch.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        earlier = datetime.now(UTC) - timedelta(days=1)
        add_snapshot(session, source, tmp_path, PAGE.format(SCHOLARSHIP + APPLY), "a" * 64, earlier)
        extract_source(session, FakeLLM(), source)

        add_snapshot(session, source, tmp_path, PAGE.format(APPLY + SCHOLARSHIP), "b" * 64, datetime.now(UTC))
        llm = FakeLLM()
        result = extract_source(session, llm, source)

        assert llm.calls == 0  # 沒有呼叫 AI
        assert result == "unchanged"
        row = session.query(Scholarship).filter_by(source_id=source.id, key=MAIN_KEY).one()
        assert row.extracted["meta"]["snapshots"] == ["b" * 64]  # 記下新的快照，之後比對用新版
    finally:
        session.rollback()
        session.close()


def test_no_forced_reextract_after_30_days(tmp_path: Path) -> None:
    # 2026-12-06 使用者選 2C：超過 30 天沒重抽，只要文字沒真正變動，就不再強制重抽
    session = SessionLocal()
    try:
        source = Source(name="Test 2C", url="https://test-2c.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        earlier = datetime.now(UTC) - timedelta(days=45)
        add_snapshot(session, source, tmp_path, PAGE.format(SCHOLARSHIP + APPLY), "a" * 64, earlier)
        extract_source(session, FakeLLM(), source)
        row = session.query(Scholarship).filter_by(source_id=source.id, key=MAIN_KEY).one()
        row.last_verified_at = earlier
        session.flush()

        add_snapshot(session, source, tmp_path, PAGE.format(APPLY + SCHOLARSHIP), "b" * 64, datetime.now(UTC))
        llm = FakeLLM()
        result = extract_source(session, llm, source)

        assert llm.calls == 0
        assert result == "unchanged"
    finally:
        session.rollback()
        session.close()
