"""手動同步的指令 scripts/publish_cloud.py（issue #178）。mac、cloud 是兩個臨時資料庫（conftest.py）。"""

import pytest
from sqlalchemy import Engine, delete, text
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from scripts import publish_cloud
from tests.test_jobs_publish_db import set_cloud
from tests.test_publish_cloud_db import (
    add_misses,
    add_scholarship,
    miss,
    misses_in,
    tables,
)


@pytest.fixture
def ready(mac: Engine, cloud: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """本機兩筆獎學金，雲端有一個搜不到的字。"""
    monkeypatch.setattr(publish_cloud, "engine", mac, raising=False)
    set_cloud(cloud)
    with Session(mac) as session:
        add_scholarship(session, "One")
        add_scholarship(session, "Two")
        session.commit()
    add_misses(cloud, miss("iceland", 3, 4, 1))


def test_only_apply_writes(ready: None, mac: Engine, cloud: Engine, capsys: pytest.CaptureFixture[str]) -> None:
    assert publish_cloud.main([]) == 0
    printed = capsys.readouterr().out
    assert "scholarships" in printed and "試跑" in printed and "--apply" in printed
    assert tables(cloud, "scholarships")["scholarships"] == []
    assert misses_in(mac) == []

    assert publish_cloud.main(["--apply"]) == 0
    assert len(tables(cloud, "scholarships")["scholarships"]) == 2
    assert misses_in(mac) == [("iceland", 3, 4, 1)]


def test_stops_with_the_reason_and_force_goes_on(
    ready: None, mac: Engine, cloud: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    publish_cloud.main(["--apply"])
    with Session(mac) as session:
        session.execute(delete(Scholarship).where(Scholarship.name == "One"))
        session.commit()
    assert publish_cloud.main(["--apply"]) == 1
    assert "2 筆變成 1 筆" in capsys.readouterr().err
    assert publish_cloud.main(["--apply", "--force"]) == 0
    with cloud.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM scholarships")) == 1


def test_says_what_to_do_without_a_cloud_setting(capsys: pytest.CaptureFixture[str]) -> None:
    assert publish_cloud.main([]) == 1
    assert "CLOUD_DATABASE_DIRECT_URL" in capsys.readouterr().err
