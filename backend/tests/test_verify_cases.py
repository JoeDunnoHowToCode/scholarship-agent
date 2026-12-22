"""考題程式的判分（issue #149）：該擋的放行、或該過的被擋，都要以結束碼 1 結束。不呼叫真的 AI。"""

from typing import Any

import pytest

from app.features.scholarships.verify import ClaimVerdict, Verdicts
from scripts import verify_cases

CASES = [
    {"id": 1, "field": "nationality", "value": "all", "evidence": "Citizens of any country may apply", "expected": True},
    {"id": 2, "field": "nationality", "value": "all", "evidence": "international students", "expected": False},
]


class FakeLLM:
    """照固定的答案回答；每次花 1 元台幣左右。"""

    def __init__(self, supports: set[str]) -> None:
        self.supports, self.calls = supports, 0

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        self.calls += 1
        supported = any(f"「{quote}」" in prompt for quote in self.supports)
        return Verdicts(verdicts=[ClaimVerdict(claim="nationality", supported=supported, reason="理由")])

    def cost_usd(self) -> float:
        return self.calls / 32


def test_every_case_as_expected_ends_with_zero(capsys: pytest.CaptureFixture[str]) -> None:
    # 舊版答錯沒關係，只看最後一個版本（新版）
    llms = {"verify-5": FakeLLM(set()), "verify-6": FakeLLM({"Citizens of any country may apply"})}
    assert verify_cases.run(CASES, llms, max_ntd=10) == 0
    assert "NT$4.00" in capsys.readouterr().out  # 印出兩版加起來的費用


def test_a_blocked_case_let_through_ends_with_one(capsys: pytest.CaptureFixture[str]) -> None:
    llms = {"verify-6": FakeLLM({"Citizens of any country may apply", "international students"})}
    assert verify_cases.run(CASES, llms, max_ntd=10) == 1
    assert "不該放行 1 題" in capsys.readouterr().out


def test_it_stops_before_going_over_the_cost_limit() -> None:
    llm = FakeLLM(set())
    with pytest.raises(SystemExit, match="上限"):
        verify_cases.run(CASES, {"verify-6": llm}, max_ntd=1)
    assert llm.calls == 1
