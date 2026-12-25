"""補上已存申請期的開放日（issue #170）：真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships.models import Cycle, Scholarship
from app.shared.db import SessionLocal
from scripts import fill_opening_years

QUOTE = "from November 1st to February 15th 2027"
WINDOW = {"kind": "scholarship", "opens_year": None, "opens_month": 11, "opens_day": 1,
          "closes_year": 2027, "closes_month": 2, "closes_day": 15, "evidence": QUOTE}
CLOSES = datetime(2027, 2, 15, 22, 59, tzinfo=UTC)
OPENS = datetime(2026, 10, 31, 23, 0, tzinfo=UTC)  # 巴黎 11/1 00:00


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add(session: Session, *windows: dict[str, object], verification: str = "supported") -> Cycle:
    row = Scholarship(name="Test fill opening", extracted={"windows": list(windows)})
    session.add(row)
    session.flush()
    cycle = Cycle(scholarship_id=row.id, closes_at=CLOSES, timezone="Europe/Paris", status="open",
                  evidence=QUOTE, verification=verification)
    session.add(cycle)
    session.flush()
    return cycle


def state(session: Session, cycle: Cycle) -> tuple[object, ...]:
    session.refresh(cycle)
    return cycle.opens_at, cycle.closes_at, cycle.verification


def test_dry_run_is_the_default_and_writes_nothing(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    cycle = add(session, WINDOW)
    assert fill_opening_years.run(session, []) == 0
    assert f"{cycle.scholarship_id}\t2026-11-01" in capsys.readouterr().out
    assert state(session, cycle) == (None, CLOSES, "supported")


def test_apply_fills_only_the_opening_day_and_restore_undoes_it(session: Session, tmp_path: Path) -> None:
    checked = add(session, WINDOW)
    inferred = add(session, WINDOW, verification="year_inferred")
    other_round = add(session, {**WINDOW, "closes_month": 5})  # 不是同一個申請期：不動
    backup = tmp_path / "backup.json"

    assert fill_opening_years.run(session, ["--apply", "--backup", str(backup)]) == 0
    assert state(session, checked) == (OPENS, CLOSES, "opens_year_inferred")
    assert state(session, inferred) == (OPENS, CLOSES, "year_inferred")
    assert state(session, other_round) == (None, CLOSES, "supported")

    assert fill_opening_years.run(session, ["--restore", str(backup)]) == 0
    assert state(session, checked) == (None, CLOSES, "supported")
