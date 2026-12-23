"""斷路器記下是哪個來源造成的，那個來源停用後自動關回（ADR-141）。

handle_error 會 commit，所以用 savepoint：Session 的 commit 只結束一個 savepoint，
最外層的交易在測試結束時整個復原，真的斷路器狀態不會被動到。送通知的工作換成什麼都不做。
"""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from app.features.pipeline import breaker, jobs
from app.features.pipeline.errors import CostLimitError
from app.features.sources.models import Source, SourceKind
from app.shared.db import engine


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    monkeypatch.setattr(jobs, "notify_soon", lambda: None)  # 不要真的排一件送通知的工作
    with engine.connect() as connection:
        outer = connection.begin()
        db = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            breaker.reset(db)  # 不管真的斷路器現在開不開，測試都從關著開始
            db.flush()
            yield db
        finally:
            db.close()
            outer.rollback()


def add_source(db: Session) -> Source:
    source = Source(name="Test breaker source", url="https://test-breaker.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    return source


def test_a_source_that_costs_too_much_records_itself_on_the_breaker(session: Session) -> None:
    source = add_source(session)
    jobs.handle_error(session, source.id, CostLimitError(f"來源 {source.id} 花了 NT$6.7，超過 NT$5.0"))
    row = breaker.get(session)
    assert row is not None and row.opened_at is not None
    assert row.source_id == source.id


def system_titles(db: Session) -> list[str]:
    from sqlalchemy import select

    from app.features.notifications.models import Event

    return [e.payload.get("title", "") for e in db.scalars(select(Event).where(Event.kind == "system"))]


def test_the_breaker_resets_itself_when_its_source_is_disabled(session: Session) -> None:
    # 11-25：造成問題的來源同一次工作就被停用了，斷路器卻等了 3 天才有人重設
    from datetime import UTC, datetime

    source = add_source(session)
    breaker.open_breaker(session, f"CostLimitError: 來源 {source.id} 花了 NT$6.7，超過 NT$5.0", source.id)
    source.enabled = False
    session.flush()
    jobs.auto_reset_breaker(session, datetime.now(UTC))
    assert breaker.is_open(session) is False
    assert any("斷路器自動恢復" in title for title in system_titles(session))


@pytest.mark.parametrize("cause", ["source_still_checked", "monthly_cap"])
def test_the_breaker_stays_open_otherwise(session: Session, cause: str) -> None:
    # 那個來源還在每日檢查裡（可能還會再花太多），或不是單一來源造成的（每月上限）：照 ADR-056 等你重設
    from datetime import UTC, datetime

    source = add_source(session)
    if cause == "source_still_checked":
        breaker.open_breaker(session, f"CostLimitError: 來源 {source.id} 花了 NT$6.7，超過 NT$5.0", source.id)
    else:
        breaker.open_breaker(session, "MonthlyCapError: 本月 AI 費用已達上限")
    session.flush()
    assert jobs.auto_reset_breaker(session, datetime.now(UTC)) is False
    assert breaker.is_open(session) is True


def test_a_used_up_gemini_spending_cap_opens_the_breaker_and_notifies(session: Session) -> None:
    # issue #163：以前當成暫時限速一直重試，斷路器沒開、也沒有通知（訊息依據見 test_pipeline_errors.py）
    from google.genai.errors import ClientError

    from app.core.llm.gemini import LLMError

    source = add_source(session)
    error = LLMError("GoogleRateLimitError: 429 RESOURCE_EXHAUSTED")
    error.__cause__ = ClientError(429, {"error": {
        "code": 429, "message": "Your project has exceeded its monthly spending cap.", "status": "RESOURCE_EXHAUSTED"}})
    before = system_titles(session).count("斷路器打開：AI 步驟暫停")
    try:
        result = jobs.handle_error(session, source.id, error)["result"]
    except LLMError:
        result = "retry"
    assert result == "paused"
    row = breaker.get(session)
    assert row is not None and row.opened_at is not None
    assert row.source_id is None  # 不是這個來源的錯：不會因為它停用就自動關回（ADR-141）
    assert system_titles(session).count("斷路器打開：AI 步驟暫停") == before + 1
