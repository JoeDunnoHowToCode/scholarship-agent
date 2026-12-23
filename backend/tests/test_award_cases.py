"""「是不是這一筆」考題的判分（issue #162）：抓到夠多錯的、幾乎不誤擋對的才算過。不呼叫真的 AI。"""

import json
from typing import Any

import pytest

from app.features.scholarships.verify import ClaimVerdict, Verdicts

PAGE = "Main Award\nScholars receive 1,400 EUR per month.\nOther Grant\nStudents receive 310 EUR per month."


def case(field: str, expected: bool, item: dict[str, Any]) -> dict[str, Any]:
    return {"id": 1, "field": field, "name": "Main Award", "how_to_apply": "unclear", "expected": expected, "item": item}


def money(value: float, evidence: str) -> dict[str, Any]:
    return {"value": value, "percent": None, "currency": "EUR", "period": "month", "kind": "living_allowance",
            "applies_to": None, "evidence": evidence}


CASES = [
    case("amount", True, money(1400, "Scholars receive 1,400 EUR per month.")),
    case("amount", False, money(310, "Students receive 310 EUR per month.")),
    case("deadline", False, {"label": None, "closes_year": None, "closes_month": 11, "closes_day": 11,
                             "kind": "scholarship", "evidence": "Other Grant"}),
    case("summary", False, {"text": "每月 310 歐元。", "evidence": "Students receive 310 EUR per month."}),
]


class FakeLLM:
    """引用裡有 blocked 這段字的就判不支持；每次花 1 元台幣。"""

    def __init__(self, *blocked: str) -> None:
        self.blocked, self.calls = blocked, 0

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        self.calls += 1
        line = next(x for x in prompt.splitlines() if x.startswith("- ") and "引用 = 「" in x)
        quote = line.split("引用 = 「")[1].split("」")[0]
        return Verdicts(verdicts=[ClaimVerdict(claim=line[2:].split("：")[0], reason="理由",
                                               supported=not any(b in quote for b in self.blocked))])

    def cost_usd(self) -> float:
        return self.calls / 32


def test_the_exam_counts_caught_and_wrongly_blocked_cases(capsys: pytest.CaptureFixture[str]) -> None:
    from scripts import award_cases

    pages = [PAGE] * len(CASES)
    assert award_cases.run(CASES, pages, [FakeLLM("310", "Other")], need=3, max_ntd=10) == 0
    report = capsys.readouterr().out
    assert "錯的抓到 3／3" in report and "對的誤擋 0／1" in report and "NT$4.00" in report
    assert award_cases.run(CASES, pages, [FakeLLM("Other")], need=3, max_ntd=10) == 1  # 只抓到 1 題
    assert award_cases.run(CASES * 2, pages * 2, [FakeLLM("EUR", "Other")], need=3, max_ntd=10) == 1  # 誤擋 2 題
    with pytest.raises(SystemExit, match="上限"):
        award_cases.run(CASES, pages, [FakeLLM()], need=3, max_ntd=2)


def test_the_case_file_has_twenty_wrong_and_twenty_right() -> None:
    from scripts import award_cases

    cases = json.loads(award_cases.CASES_FILE.read_text(encoding="utf-8"))
    assert [sum(c["expected"] is e for c in cases) for e in (False, True)] == [20, 20]
