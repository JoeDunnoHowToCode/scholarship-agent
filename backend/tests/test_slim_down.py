"""架構瘦身第一層單元測試（2026-12-14 選 2C 與空白頁 bug 修復），不連資料庫與真實 AI。"""

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from app.features.pipeline import jobs
from app.features.sources.models import SourceStatus


def test_discover_today_runs_only_new_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    """2C：背景發掘只留「壞掉來源找新網址」，不再跑逐校找（schools=[]）與搜尋補漏（search=False）。"""
    recorded: list[tuple[list[int], bool, list[int]]] = []
    fake_session = object()

    @contextmanager
    def fake_session_local() -> Any:
        yield fake_session

    monkeypatch.setattr(jobs, "SessionLocal", fake_session_local)
    monkeypatch.setattr(jobs.breaker, "is_open", lambda _s: False)
    monkeypatch.setattr(jobs, "new_url_targets", lambda _s, _now: [42])
    monkeypatch.setattr(jobs, "schools_left_today", lambda *_a: pytest.fail("不應呼叫 schools_left_today"), raising=False)
    monkeypatch.setattr(jobs, "real_deps", lambda *_a: object())
    monkeypatch.setattr(jobs, "notify_new_urls", lambda *_a: False)

    def fake_discover(_deps: Any, _now: Any, schools: list[int], search: bool, new_urls: list[int]) -> Any:
        recorded.append((schools, search, new_urls))
        return SimpleNamespace(stopped=None, new_urls=[], searched=None, schools=0, candidates=0, errors=0)

    monkeypatch.setattr(jobs, "discover", fake_discover)
    monkeypatch.setattr(jobs, "describe", lambda _s: "ok")

    assert jobs.discover_today() == "ok"
    assert recorded == [([], False, [42])]

    # 沒有需要找新網址的來源時，直接結束、完全不呼叫 discover
    monkeypatch.setattr(jobs, "new_url_targets", lambda _s, _now: [])
    monkeypatch.setattr(jobs, "discover", lambda *_a: pytest.fail("沒有目標時不應呼叫 discover"))
    assert "沒有" in jobs.discover_today()


def test_unchanged_source_with_zero_chunks_reports_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """來源 #151 空白頁：extract_source 回 unchanged 且目前沒有 chunks，仍應回報 unchanged 而非 extracted。"""
    source = SimpleNamespace(id=151, name="Mbuild", url="http://www.mbuild.eu/", manual_reason=None, status=SourceStatus.APPROVED)
    scalar_results = iter([True, False])  # 第 1 次查 Snapshot 存在，第 2 次查 Chunk 不存在

    class FakeSession:
        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, _model: Any, _pk: int) -> Any:
            return source

        def scalar(self, _query: Any) -> bool:
            return next(scalar_results)

        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    class FakeLLM:
        def cost_usd(self) -> float:
            return 0.0

    monkeypatch.setattr(jobs, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(jobs, "still_blocked", lambda *_a: False)
    monkeypatch.setattr(jobs.breaker, "is_open", lambda _s: False)
    monkeypatch.setattr(jobs, "make_picker", lambda: (None, None))
    monkeypatch.setattr(jobs, "fetch_interval", lambda _s: 0.0)
    monkeypatch.setattr(jobs, "HttpFetcher", lambda _i: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(jobs, "fetch_source", lambda *_a: None)
    monkeypatch.setattr(jobs, "gemini", lambda **_kw: FakeLLM())
    monkeypatch.setattr(jobs, "extract_source", lambda *_a: "unchanged")
    monkeypatch.setattr(jobs, "summarize_source", lambda *_a: 0)
    monkeypatch.setattr(jobs, "GeminiEmbedder", lambda *_a: object())
    monkeypatch.setattr(jobs, "review_after_extraction", lambda *_a: None)
    monkeypatch.setattr(jobs, "index_source", lambda *_a: None)
    monkeypatch.setattr(jobs, "index_scholarship", lambda *_a: 0)

    result = jobs.process_source(151)
    assert result["result"] == "unchanged"
