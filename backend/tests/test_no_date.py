"""沒有申請期的原因由程式決定（ADR-119，總檢查 C1）：依抽取結果找出第一個符合的原因，網頁照實寫出來。"""

from datetime import date
from typing import Any

import pytest

from app.features.scholarships import cycles


TODAY = date(2026, 10, 1)


def window(kind: str = "scholarship", **dates: int | None) -> dict[str, Any]:
    base = {"kind": kind, "opens_year": None, "opens_month": None, "opens_day": None,
            "closes_year": None, "closes_month": None, "closes_day": None}
    return {**base, **dates}


@pytest.mark.parametrize(
    ("extracted", "reachable", "expected"),
    [
        # 原文寫明這一屆不提供（段 3 會封存）
        ({"offered": "no", "windows": [window()]}, True, "not_offered"),
        # 網站最近抓不到：資料停在以前
        ({"windows": []}, False, "unreachable"),
        # Coventry：「There is no application required ... automatically credited」
        ({"how_to_apply": "automatic", "windows": []}, True, "no_application"),
        ({"how_to_apply": "after_enrolment", "windows": []}, True, "no_application"),
        # 隨入學一起審，但這幾頁沒寫入學截止日
        ({"how_to_apply": "with_admission", "windows": []}, True, "admission_date_elsewhere"),
        # 11-21 重新檢查：隨入學一起審，但原文說日期還沒公布（「applications open late November 2026」），
        # 原因是「還沒公布」，不是「入學日期在別頁」
        ({"how_to_apply": "with_admission", "missing_date": "not_announced", "windows": []}, True, "not_announced"),
        # BIOPHAM：「NEXT CALL FOR APPLICATIONS Opening: 1 November 2026」，只有開放日
        ({"windows": [window(opens_year=2026, opens_month=11, opens_day=1)]}, True, "not_announced"),
        ({"missing_date": "not_announced", "windows": []}, True, "not_announced"),
        # Chevening：「October 2026 Applications close」，沒寫哪一天
        ({"windows": [window(closes_year=2026, closes_month=10)]}, True, "month_only"),
        ({"missing_date": "rolling", "windows": []}, True, "rolling"),
        ({"missing_date": "elsewhere", "windows": []}, True, "elsewhere"),
        # 只有付款期限（早鳥折扣）也不是獎學金的截止日；什麼都沒提
        ({"windows": [window("payment", closes_year=2027, closes_month=8, closes_day=1)]}, True, "not_found"),
        ({}, True, "not_found"),
    ],
)
def test_the_first_matching_reason_explains_a_missing_application_period(
    extracted: dict[str, Any], reachable: bool, expected: str
) -> None:
    assert cycles.no_date_reason(extracted, has_cycles=False, reachable=reachable, today=TODAY) == expected


@pytest.mark.parametrize(
    ("extra", "reachable", "expected"),
    [
        # issue #170 第 4 條（#3829）：官網明寫「open throughout the year」，不能被「和入學一起申請」蓋掉
        ({"how_to_apply": "with_admission"}, True, "rolling"),
        # 這一屆不提供、網站抓不到，仍然比「隨時可以申請」重要
        ({"how_to_apply": "with_admission", "offered": "no"}, True, "not_offered"),
        ({"how_to_apply": "with_admission"}, False, "unreachable"),
    ],
)
def test_a_site_that_says_apply_any_time_wins_over_how_to_apply(
    extra: dict[str, Any], reachable: bool, expected: str
) -> None:
    extracted = {"missing_date": "rolling", "windows": [], **extra}
    assert cycles.no_date_reason(extracted, has_cycles=False, reachable=reachable, today=TODAY) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 11, 22), "not_announced"),  # 前一天：還沒開放
        (date(2026, 11, 23), "open_no_deadline"),  # 開放當天起
        (date(2027, 11, 24), "not_announced"),  # 開放超過一年：那一屆早就過了，不能說「已開放」
    ],
)
def test_an_opened_round_without_a_deadline_is_open_not_unannounced(today: date, expected: str) -> None:
    # issue #170 第 5 條（#37）：官網寫 11 月 23 日開放、沒寫截止日
    extracted = {"how_to_apply": "with_admission", "missing_date": "not_announced",
                 "windows": [window(opens_year=2026, opens_month=11, opens_day=23)]}
    reason = cycles.no_date_reason(extracted, has_cycles=False, reachable=True, today=today)
    assert reason == expected
    if expected == "open_no_deadline":
        assert cycles.no_date_sentence(reason, extracted, last_seen=None) == "已開放，官網沒寫截止日"


def test_a_scholarship_with_an_application_period_needs_no_reason() -> None:
    assert cycles.no_date_reason({"how_to_apply": "automatic"}, has_cycles=True, reachable=True, today=TODAY) is None


@pytest.mark.parametrize(
    ("reason", "extracted", "expected"),
    [
        # 段 9（ADR-119）：網頁上的一句話說「這代表什麼、你要做什麼」，不用內部代碼
        ("not_offered", {}, "官網寫明這一屆不提供這個獎學金"),
        ("unreachable", {}, "官網最近抓不到，資料停在 2026-11-10，請直接看官網"),
        ("no_application", {"how_to_apply": "automatic"}, "不用另外申請：符合條件就自動給"),
        ("no_application", {"how_to_apply": "after_enrolment"}, "入學後才申請，入學前沒有截止日"),
        ("admission_date_elsewhere", {}, "跟著入學申請一起審，截止日就是入學申請的截止日；官網這幾頁沒寫，請看學校的入學申請頁"),
        ("not_announced", {"windows": [window(opens_year=2026, opens_month=11, opens_day=1)]},
         "下一屆的截止日還沒公布（2026-11-01 開放）"),
        # issue #170 第 3 條：沒有截止日可以推算年份時，照官網寫月日
        ("not_announced", {"windows": [window(opens_month=11, opens_day=1)]},
         "下一屆的截止日還沒公布（11 月 1 日開放，官網沒寫年份）"),
        ("month_only", {"windows": [window(opens_month=11, opens_day=1, closes_month=3)]},
         "官網只寫 3 月截止，沒寫哪一天（11 月 1 日開放，官網沒寫年份）"),
        ("not_announced", {}, "下一屆的截止日還沒公布"),
        ("month_only", {"windows": [window(closes_year=2026, closes_month=10)]}, "官網只寫 2026 年 10 月截止，沒寫哪一天"),
        ("month_only", {"windows": [window(closes_month=3)]}, "官網只寫 3 月截止，沒寫哪一天"),
        ("rolling", {}, "隨時可以申請"),
        ("elsewhere", {}, "官網說日期寫在別的網頁，請看官網"),
        ("not_found", {}, "官網這幾頁都沒寫截止日，請看官網"),
        (None, {}, None),
    ],
)
def test_each_reason_becomes_one_plain_sentence(reason: str | None, extracted: dict[str, Any], expected: str | None) -> None:
    from datetime import UTC, datetime

    seen = datetime(2026, 11, 10, 3, 0, tzinfo=UTC)
    assert cycles.no_date_sentence(reason, extracted, last_seen=seen) == expected


def test_an_unreachable_site_without_a_known_last_visit_gives_no_date() -> None:
    # 段 9：不知道最後一次抓到官網是哪天時（例如評分的原因），不寫假的日期
    assert cycles.no_date_sentence("unreachable", {}, last_seen=None) == "官網最近抓不到，請直接看官網"
