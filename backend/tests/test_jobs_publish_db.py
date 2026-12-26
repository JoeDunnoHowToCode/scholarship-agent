"""每日檢查收尾後自動同步到雲端（issue #178）。mac、cloud 是兩個臨時資料庫（conftest.py），測完就刪。"""

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.features.notifications.models import Event
from app.features.pipeline import jobs
from app.features.pipeline.models import Run
from app.features.publish import cloud as publishing
from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal
from app.shared.db import engine as test_engine
from tests.test_publish_cloud_db import add_scholarship


class FakeQueue:
    """不連 Redis；放進來的工作只記名稱，不執行。"""

    def __init__(self) -> None:
        self.names: list[str] = []

    def enqueue(self, job: Callable[..., Any], *_: Any, **__: Any) -> None:
        self.names.append(job.__name__)


@pytest.fixture
def queue(mac: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeQueue]:
    """收尾工作改用臨時資料庫 mac，並且不連 Redis。"""
    fake = FakeQueue()
    monkeypatch.setattr(jobs, "queue", lambda: fake)
    SessionLocal.configure(bind=mac)
    yield fake
    SessionLocal.configure(bind=test_engine)


def set_cloud(database: Engine) -> None:
    url = database.url.render_as_string(hide_password=False).replace("+psycopg", "")  # Neon 給的寫法
    publishing.CLOUD_ENV_FILE.write_text(f"CLOUD_DATABASE_DIRECT_URL={url}\nCLOUD_DATABASE_URL=not-used-here\n")


def finish(mac: Engine) -> tuple[str, list[str]]:
    """跑一次收尾；回傳它的結果與每日報告的內容。"""
    now = datetime.now(UTC)
    with Session(mac) as session:
        add_scholarship(session, "Grant")
        run = Run(local_date=date(2026, 12, 27), started_at=now, counts={})
        session.add(run)
        session.commit()
        run_id = run.id
    result = jobs.finish_daily_run(run_id)
    with Session(mac) as session:
        assert session.get_one(Run, run_id).finished_at is not None  # 收尾本身一定要成功
        report = session.scalars(select(Event).where(Event.dedup_key == f"run:{run_id}")).one()
        return result, report.payload["lines"]


def test_the_website_is_updated_after_the_daily_check(mac: Engine, cloud: Engine, queue: FakeQueue) -> None:
    set_cloud(cloud)
    result, lines = finish(mac)
    with Session(cloud) as session:
        assert session.scalars(select(Scholarship.name)).all() == ["Grant"]
    assert "雲端網站已更新：訪客看得到 1 筆" in result
    assert "雲端" not in "".join(lines)
    assert queue.names == ["send_events", "discover_today"]


def test_a_failed_update_only_adds_a_line_to_the_report(mac: Engine, cloud: Engine, queue: FakeQueue) -> None:
    set_cloud(cloud)
    with cloud.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = 'older'"))
    _, lines = finish(mac)
    assert lines[-1].startswith("雲端網站沒有更新，訪客看到的是上次的資料：雲端資料表的版本是 older")
    assert queue.names == ["send_events", "discover_today"]


def test_nothing_happens_without_a_cloud_setting(mac: Engine, queue: FakeQueue) -> None:
    result, lines = finish(mac)
    assert "雲端" not in result + "".join(lines)
    assert queue.names == ["send_events", "discover_today"]
