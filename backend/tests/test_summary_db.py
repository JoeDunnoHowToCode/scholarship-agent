"""獎學金說明寫進資料庫（docs/summary-plan.md）：真的資料庫，交易裡跑完就復原；假的 AI。"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.features.scholarships import api, summary
from app.features.scholarships.models import Scholarship
from app.features.scholarships.schemas import SummaryDraft, SummarySentence
from app.features.scholarships.verify import ClaimVerdict, Verdicts
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal

TEXT = "The Test Foundation offers 20 scholarships to non-EU students."


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        self.calls += 1
        if schema is SummaryDraft:
            return SummaryDraft(sentences=[
                SummarySentence(text="由 Test Foundation 提供 20 個名額。", evidence="The Test Foundation offers 20 scholarships"),
                SummarySentence(text="給所有學生。", evidence="open to everyone"),  # 引用不在原文
            ])
        return Verdicts(verdicts=[ClaimVerdict(claim="s0", supported=True, reason="")])


def scholarship(session: Session, tmp_path: Path) -> Scholarship:
    page = tmp_path / "page.html"
    page.write_text(f"<html><body><p>{TEXT}</p></body></html>", encoding="utf-8")
    source = Source(name="Test summary", url="https://test-summary.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    now = datetime.now(UTC)
    session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=now, seen_at=now,
                         content_hash="f" * 64, file_path=str(page), http_status=200, etag=None, last_modified=None))
    row = Scholarship(name="Test summary", source_id=source.id, countries=["SE"], degrees=["master"],
                      nationality_scope="all", nationalities=[],
                      extracted={"meta": {"snapshots": ["f" * 64]}, "verification": {}})
    session.add(row)
    session.flush()
    return row


def test_ensure_summary_writes_once_per_version(tmp_path: Path) -> None:
    session = SessionLocal()
    try:
        row = scholarship(session, tmp_path)
        llm = FakeLLM()
        assert summary.ensure_summary(session, llm, row) is True
        assert row.extracted["summary_from"] == summary.SUMMARY_VERSION
        assert [s["status"] for s in row.extracted["summary"]] == ["supported", "quote_not_found"]
        # 已經是最新版本：不再呼叫 AI
        calls = llm.calls
        assert summary.ensure_summary(session, llm, row) is False
        assert llm.calls == calls
    finally:
        session.rollback()
        session.close()


def test_detail_returns_only_checked_sentences(tmp_path: Path) -> None:
    session = SessionLocal()
    try:
        row = scholarship(session, tmp_path)
        summary.ensure_summary(session, FakeLLM(), row)
        session.flush()
        detail = api.read_scholarship(row.id, session)
        assert [(s.text, s.evidence) for s in detail.summary] == [
            ("由 Test Foundation 提供 20 個名額。", "The Test Foundation offers 20 scholarships"),
        ]
    finally:
        session.rollback()
        session.close()


def test_every_scholarship_of_a_source_gets_a_summary(tmp_path: Path) -> None:
    # ADR-108：一頁有好幾筆獎學金時，抽完後每一筆都要補說明，不是只有第一筆
    session = SessionLocal()
    try:
        main = scholarship(session, tmp_path)
        other = Scholarship(name="Test other", source_id=main.source_id, key="othergrant", countries=["SE"],
                            degrees=["master"], nationality_scope="all", nationalities=[],
                            extracted={"meta": {"snapshots": ["f" * 64]}, "verification": {}})
        session.add(other)
        session.flush()
        assert main.source_id is not None
        assert summary.summarize_source(session, FakeLLM(), main.source_id) == 2
        assert main.extracted["summary_from"] == other.extracted["summary_from"] == summary.SUMMARY_VERSION
    finally:
        session.rollback()
        session.close()


def test_the_summary_is_about_this_scholarship_only(tmp_path: Path) -> None:
    # issue #162：一頁有好幾筆獎學金時，介紹常寫成別筆的（總檢查 85 頁）
    prompts: list[str] = []

    class TwoAwards(FakeLLM):
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            prompts.append(prompt)
            if schema is SummaryDraft:
                return SummaryDraft(sentences=[
                    SummarySentence(text="由 Test Foundation 提供 20 個名額。", evidence="The Test Foundation offers 20 scholarships"),
                    SummarySentence(text="每月 310 歐元。", evidence="Students receive 310 EUR per month."),
                ])
            return Verdicts(verdicts=[ClaimVerdict(claim="s0", supported=True, reason=""),
                                      ClaimVerdict(claim="s1", supported=False, reason="講的是 Solidarity Grant")])

    session = SessionLocal()
    try:
        row = scholarship(session, tmp_path)
        page = tmp_path / "page.html"
        page.write_text(f"<p>{TEXT}</p><h2>Solidarity Grant</h2><p>Students receive 310 EUR per month.</p>", encoding="utf-8")
        money = {"value": 1400, "currency": "EUR", "period": "month", "kind": "living_allowance", "applies_to": None,
                 "evidence": TEXT}
        row.extracted = {**row.extracted, "amounts": [money, {**money, "value": 310}],
                         "verification": {"amounts": ["supported", "not_supported"]}}
        summary.ensure_summary(session, TwoAwards(), row)
        session.flush()

        write, check = prompts
        # 寫的時候知道是哪一筆：名稱、學位、核對通過的金額（沒通過的可能是別筆的，不給）
        assert "Test summary" in write and "碩士" in write and "1,400 EUR" in write and "每月 310 EUR" not in write
        # 核對時看得到名稱，以及引用上面的標題
        asked = next(line for line in check.splitlines() if line.startswith("- s1："))
        assert "「Test summary」" in check and "Solidarity Grant" in asked
        assert [s.text for s in api.read_scholarship(row.id, session).summary] == ["由 Test Foundation 提供 20 個名額。"]
    finally:
        session.rollback()
        session.close()


def test_a_summary_written_by_the_previous_version_is_kept(tmp_path: Path) -> None:
    # issue #162：改版只用在新抽的頁；現有約 300 頁不重寫，也不因重抽而重寫（避免付費呼叫）
    session = SessionLocal()
    try:
        row = scholarship(session, tmp_path)
        old = {"summary": [{"text": "由 Test Foundation 提供。", "evidence": TEXT, "status": "supported"}],
               "summary_from": "summary-1"}
        row.extracted = {**row.extracted, **old}
        llm = FakeLLM()

        assert not summary.needs_summary(row)
        assert summary.ensure_summary(session, llm, row) is False and llm.calls == 0
        # 重抽後引用還在：原樣沿用，版本照實記舊的
        assert summary.reusable_summary(row.extracted, TEXT) == old
    finally:
        session.rollback()
        session.close()
