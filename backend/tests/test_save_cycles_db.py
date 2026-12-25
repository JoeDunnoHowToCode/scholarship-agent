"""申請期只從「申請這個獎學金」的日期產生（ADR-105）。真的資料庫，交易裡跑完就復原。"""

from datetime import UTC
from typing import Any

import pytest
from sqlalchemy import select

from app.features.scholarships.extract import save_cycles
from app.features.scholarships.models import Cycle, Scholarship
from app.features.scholarships.schemas import WindowDraft
from app.shared.db import SessionLocal


def window(day: int, kind: str) -> WindowDraft:
    return WindowDraft.model_validate({
        "label": None, "intake": "2027", "opens_year": None, "opens_month": None, "opens_day": None,
        "closes_year": 2027, "closes_month": 3, "closes_day": day, "closes_time": None, "timezone": "Europe/Paris",
        "nationality_scope": "all", "nationalities": [], "funding": "any", "evidence": f"{day} March 2027",
        "kind": kind,
    })


def test_only_scholarship_dates_become_cycles_and_not_when_it_is_not_offered() -> None:
    session = SessionLocal()
    try:
        row = Scholarship(name="Test kinds", countries=["FR"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted={})
        session.add(row)
        session.flush()
        windows = [window(1, "scholarship"), window(9, "document"), window(16, "payment"), window(20, "admission_only")]
        save_cycles(session, row, windows, ["supported"] * 4)
        days = sorted(c.closes_at.day for c in session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)))
        assert days == [1]  # 補件、繳費、只有入學的日期不是申請期
        # 原文寫明這次不提供：一個申請期都不建
        save_cycles(session, row, windows, ["supported"] * 4, offered="no")
        assert session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)).all() == []
    finally:
        session.rollback()
        session.close()


def test_a_date_without_a_year_becomes_the_next_such_day_marked_year_inferred() -> None:
    # B3 B（ADR-110）：原文只寫月日，AI 不填年份（驗證狀態 incomplete）；程式取今天以後最近的那一天，
    # 標 year_inferred；它不是預估（estimated 照舊是 False），所以照常送提醒
    from datetime import UTC, datetime

    session = SessionLocal()
    try:
        row = Scholarship(name="Test inferred year", countries=["FR"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted={})
        session.add(row)
        session.flush()
        no_year = window(1, "scholarship").model_copy(update={"closes_year": None, "evidence": "1 March"})
        no_day = window(1, "scholarship").model_copy(update={"closes_year": None, "closes_day": None})
        save_cycles(session, row, [no_year, no_day], ["incomplete", "incomplete"])
        today = datetime.now(UTC).date()
        expected_year = today.year if (3, 1) >= (today.month, today.day) else today.year + 1
        built = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)).all()
        assert [(c.closes_at.year, c.closes_at.month, c.closes_at.day) for c in built] == [(expected_year, 3, 1)]
        assert (built[0].verification, built[0].estimated) == ("year_inferred", False)  # 沒有日的照舊不建
    finally:
        session.rollback()
        session.close()


def test_a_year_the_ai_added_to_a_quote_without_a_year_is_replaced_by_the_inferred_year() -> None:
    # 總檢查 C1 第 4 種：WOCC 原文「Candidatez du 16/11 au 21/03」沒寫年份，AI 卻填了 2027；
    # 核對發現年份不在引用裡（year_not_in_quote），以前整筆丟掉、沒有申請期。改成丟掉 AI 的年份，由程式推算（ADR-110）
    from datetime import UTC, datetime

    session = SessionLocal()
    try:
        row = Scholarship(name="Test AI year", countries=["FR"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted={})
        session.add(row)
        session.flush()
        ai_year = window(21, "scholarship").model_copy(
            update={"closes_year": 2031, "evidence": "Candidatez du 16/11 au 21/03"}
        )
        # 引用裡寫的是另一個年份：這是真的不一致，照舊不建（不能拿推算蓋掉原文寫的年份）
        other_year = window(9, "scholarship").model_copy(update={"closes_year": 2031, "evidence": "9 March 2026"})
        save_cycles(session, row, [ai_year, other_year], ["year_not_in_quote", "year_not_in_quote"])
        today = datetime.now(UTC).date()
        expected_year = today.year if (3, 21) >= (today.month, today.day) else today.year + 1
        built = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)).all()
        assert [(c.closes_at.year, c.closes_at.month, c.closes_at.day) for c in built] == [(expected_year, 3, 21)]
        assert built[0].verification == "year_inferred"
    finally:
        session.rollback()
        session.close()


def test_an_admission_deadline_is_the_scholarship_deadline_when_both_are_decided_together() -> None:
    # 總檢查 C1 第 5 種：Laurea「spring first joint application 7th – 21st January 2027」，獎學金隨入學申請一起審，
    # AI 把日期標成「只有入學」，所以沒有申請期。申請方式是 with_admission 時，入學截止日就是獎學金的截止日（ADR-119）
    session = SessionLocal()
    try:
        row = Scholarship(name="Test with admission", countries=["FI"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted={})
        session.add(row)
        session.flush()
        save_cycles(session, row, [window(21, "admission_only")], ["supported"], how_to_apply="with_admission")
        days = [c.closes_at.day for c in session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id))]
        assert days == [21]
    finally:
        session.rollback()
        session.close()


def test_an_opening_day_without_a_year_is_the_last_one_before_the_deadline() -> None:
    # issue #170 第 3 條（#98、#14）：開放日只寫月日時，用同一個申請期的截止日推算年份
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    session = SessionLocal()
    try:
        row = Scholarship(name="Test opening year", countries=["FR"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted={})
        session.add(row)
        session.flush()
        year = datetime.now(UTC).year + 2  # 用後年，測試不會過期
        base = window(15, "scholarship").model_copy(update={"closes_year": year, "evidence": f"until 15 March {year}"})
        # 11/1 → 3/15 跨年：開放日是前一年；1/1 → 3/15 同一年
        crossing = base.model_copy(update={"opens_month": 11, "opens_day": 1})
        # 截止年份也沒寫（原文是 20XY，AI 自己填了年份）：AI 填的開放年份一起丟掉重算
        no_year = base.model_copy(update={"opens_year": 2020, "opens_month": 1, "opens_day": 1,
                                          "evidence": "January 1, 20XY to March 15, 20XY"})
        # 2/30 不存在：當成沒寫開放日，申請期照樣要建
        impossible = base.model_copy(update={"opens_month": 2, "opens_day": 30})
        save_cycles(session, row, [crossing, no_year, impossible], ["supported", "year_not_in_quote", "supported"])
        built = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id).order_by(Cycle.id)).all()
        paris = ZoneInfo("Europe/Paris")
        opens = [c.opens_at.astimezone(paris).date().isoformat() if c.opens_at else None for c in built]
        assert opens == [f"{year - 1}-11-01", f"{built[1].closes_at.year}-01-01", None]
        assert [c.verification for c in built] == ["opens_year_inferred", "year_inferred", "supported"]
        assert built[0].status == "upcoming"  # 還沒到開放日，不能顯示成開放中
    finally:
        session.rollback()
        session.close()


def closing_hour(evidence: str, timezone: str | None, month: int = 1, **extracted: Any) -> tuple[str, bool]:
    """建一個當地 12:00 截止的申請期，回傳（UTC 截止時刻, 時區是不是假設的）。"""
    session = SessionLocal()
    try:
        row = Scholarship(name="Test offset", countries=["FR"], degrees=["master"], nationality_scope="all",
                          nationalities=[], extracted=extracted)
        session.add(row)
        session.flush()
        noon = window(15, "scholarship").model_copy(update={
            "closes_year": 2099, "closes_month": month, "closes_time": "12:00", "timezone": timezone, "evidence": evidence,
        })
        save_cycles(session, row, [noon], ["supported"])
        [cycle] = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id))
        return f"{cycle.closes_at.astimezone(UTC):%d %H:%M}", cycle.timezone_assumed
    finally:
        session.rollback()
        session.close()


@pytest.mark.parametrize(("evidence", "timezone", "expected"), [
    # issue #171 第 3 條（#10）：Etc/GMT 的正負號和一般寫法相反，AI 填 Etc/GMT+1 會晚 2 小時
    ("15 January 2099, 12:00 (GMT+1)", "Etc/GMT+1", "15 11:00"),
    ("15 January 2099, 12:00 UTC + 02:00", None, "15 10:00"),
    # 各種負號：減號、短破折號、一般連字號
    ("15 January 2099, 12:00 GMT−5", "Etc/GMT-5", "15 17:00"),
    ("15 January 2099, 12:00 (UTC – 5)", "Etc/GMT-5", "15 17:00"),
    ("15 January 2099, 12:00 UTC -05:00", "Etc/GMT-5", "15 17:00"),
    # 不是整點的偏移沒有對應的 Etc 時區：進位到整點，寧可早半小時也不要晚
    ("15 January 2099, 12:00 GMT+5:30", "Etc/GMT+5", "15 06:00"),
])
def test_an_offset_written_on_the_website_decides_the_deadline(evidence: str, timezone: str | None, expected: str) -> None:
    assert closing_hour(evidence, timezone) == (expected, False)


@pytest.mark.parametrize(("evidence", "timezone", "month", "expected"), [
    # 地區時區那天的偏移和原文相符：不變；夏天的巴黎是 UTC+2，和原文的 GMT+1 不符：照原文
    ("15 January 2099, 12:00 (GMT+1)", "Europe/Paris", 1, ("15 11:00", False)),
    ("15 July 2099, 12:00 (GMT+1)", "Europe/Paris", 7, ("15 11:00", False)),
    ("15 January 2099, 12:00 GMT+5:30", "Asia/Kolkata", 1, ("15 06:30", False)),
    # 沒寫數字偏移：維持現狀；GMT 後面的破折號是在分隔日期或時段，不是負的偏移
    ("15 January 2099, 12:00 Paris time", "Europe/Paris", 1, ("15 11:00", False)),
    ("15 January 2099", None, 1, ("14 22:00", True)),
    ("12:00 GMT – 5 January to 15 January 2099", "Etc/GMT", 1, ("15 12:00", False)),
    ("15 January 2099, 10:00 GMT - 12:00 GMT", "Etc/GMT", 1, ("15 12:00", False)),
])
def test_a_zone_that_agrees_with_the_website_is_kept(
    evidence: str, timezone: str | None, month: int, expected: tuple[str, bool]
) -> None:
    assert closing_hour(evidence, timezone, month) == expected


def test_a_manually_corrected_window_keeps_its_own_zone() -> None:
    # 人看過官網才改的時區（issue #162），程式不用原文的偏移量覆蓋
    manual = {"windows": {"value": [], "evidence": [], "at": "2026-12-25"}}
    assert closing_hour("15 July 2099, 12:00 (GMT+1)", "Europe/Paris", 7, manual=manual) == ("15 10:00", False)
