"""當天重試沒用的錯誤（11-08）：不重試，但當天照樣算失敗（ADR-080 的連續天數不受影響）。"""

import socket
from types import SimpleNamespace

import httpcore
import httpx
import pytest

from app.features.pipeline import jobs


def dns_error() -> BaseException:
    inner = socket.gaierror(socket.EAI_NONAME, "nodename nor servname provided, or not known")
    middle = httpcore.ConnectError("連線失敗")
    middle.__cause__ = inner
    outer = httpx.ConnectError("連線失敗")
    outer.__cause__ = middle
    return outer


def test_hopeless_errors_end_today_without_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "online", lambda: True)
    result = jobs.handle_error(None, 7, dns_error())  # type: ignore[arg-type]
    assert result["result"] == "unreachable"
    assert "gaierror" in result["detail"] and "nodename" in result["detail"]  # 記最裡面的真正原因


def test_when_offline_the_same_error_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    # 電腦斷網時 DNS 也會回「網域不存在」：不能當成官網的問題
    monkeypatch.setattr(jobs, "online", lambda: False)
    with pytest.raises(httpx.ConnectError):
        jobs.handle_error(None, 7, dns_error())  # type: ignore[arg-type]


def test_unreachable_results_count_as_failed_days() -> None:
    detail = "gaierror: [Errno 8] nodename nor servname provided"
    assert jobs.outcome_of(7, False, None, {"result": "unreachable", "detail": detail}) == (7, True, detail)
    # 重試完還失敗的：錯誤說明取最後一行
    assert jobs.outcome_of(8, True, "Traceback\n  ...\nhttpx.ConnectTimeout: timed out\n", None) == (
        8, True, "httpx.ConnectTimeout: timed out",
    )
    assert jobs.outcome_of(9, False, None, {"result": "unchanged", "detail": "內容沒變"}) == (9, False, "")
    # 每日報告的「抓不到」也把它算進去
    assert jobs.result_key(False, {"result": "unreachable"}) == "failed"
    assert jobs.result_key(True, None) == "failed"
    assert jobs.result_key(False, {"result": "noise"}) == "noise"


def test_a_missing_homepage_is_described_as_such(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.fetch.base import PageGone

    monkeypatch.setattr(jobs, "online", lambda: True)
    request = httpx.Request("GET", "https://gone.example/")
    try:
        try:
            raise httpx.HTTPStatusError("404", request=request, response=httpx.Response(404, request=request))
        except httpx.HTTPStatusError as cause:
            raise PageGone("https://gone.example/", 404) from cause
    except PageGone as error:
        result = jobs.handle_error(None, 7, error)  # type: ignore[arg-type]
    assert result["result"] == "unreachable"
    assert result["detail"].startswith("PageGone") and "404" in result["detail"]  # 不是裡面的 HTTPStatusError


def test_ai_failures_are_counted_apart_from_unreachable_sites(monkeypatch: pytest.MonkeyPatch) -> None:
    # issue #163：AI 停擺時，報告不能寫成「抓不到」；RQ 的工作換成假的，只留收尾會讀的部分
    def failed_job(exc: str) -> SimpleNamespace:
        return SimpleNamespace(is_failed=True, latest_result=lambda: SimpleNamespace(exc_string=exc))

    jobs_today = [
        failed_job("Traceback\n  ...\napp.core.llm.gemini.LLMError: GoogleRateLimitError: 429 RESOURCE_EXHAUSTED\n"),
        failed_job("Traceback\n  ...\nhttpx.ConnectTimeout: timed out\n"),
    ]
    monkeypatch.setattr(jobs, "get_current_job", lambda: SimpleNamespace(fetch_dependencies=lambda: jobs_today))
    assert jobs.summarize_dependencies() == {"ai_failed": 1, "failed": 1}
