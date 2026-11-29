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
