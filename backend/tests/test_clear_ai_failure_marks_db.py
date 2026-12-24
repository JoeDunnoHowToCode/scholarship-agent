"""清掉因為 AI 失敗而誤標的「抓不到」（issue #163）：真的資料庫，交易裡跑完就復原。"""

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal
from scripts import clear_ai_failure_marks

AI_ERROR = "app.core.llm.gemini.LLMError: GoogleRateLimitError: 429 RESOURCE_EXHAUSTED"
MARK = (4, date(2026, 12, 19), date(2026, 12, 14))


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add(session: Session, name: str, error: str) -> Source:
    source = Source(name=name, url=f"https://{name}.example/", kind=SourceKind.UNIVERSITY, last_error=error)
    source.fail_days, source.last_failed_on, source.unreachable_since = MARK
    session.add(source)
    session.flush()
    return source


def state(session: Session, source: Source) -> tuple[object, ...]:
    session.refresh(source)
    return source.fail_days, source.last_failed_on, source.unreachable_since, source.last_error


def test_dry_run_is_the_default_and_writes_nothing(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    source = add(session, "test-ai-failure", AI_ERROR)
    assert clear_ai_failure_marks.run(session, []) == 0
    assert f"{source.id}\ttest-ai-failure" in capsys.readouterr().out
    assert state(session, source) == (*MARK, AI_ERROR)


def test_apply_clears_only_ai_failure_marks_and_restore_undoes_it(session: Session, tmp_path: Path) -> None:
    ai = add(session, "test-ai-failure", AI_ERROR)
    site = add(session, "test-site-down", "httpx.ConnectTimeout: timed out")
    backup = tmp_path / "backup.json"

    assert clear_ai_failure_marks.run(session, ["--apply", "--backup", str(backup)]) == 0
    assert state(session, ai) == (0, None, None, None)
    assert state(session, site) == (*MARK, "httpx.ConnectTimeout: timed out")  # 真的抓不到的照舊
    assert str(ai.id) in json.loads(backup.read_text(encoding="utf-8"))

    assert clear_ai_failure_marks.run(session, ["--restore", str(backup)]) == 0
    assert state(session, ai) == (*MARK, AI_ERROR)
