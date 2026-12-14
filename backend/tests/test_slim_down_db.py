"""架構瘦身第一層資料庫測試（ADR-126 停止 AI 主題標記）：在交易裡跑完就復原。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.features.scholarships import summary
from app.features.scholarships.extract import extract_source
from app.features.scholarships.models import EMBEDDING_DIMENSIONS, MAIN_KEY, Scholarship
from app.features.search.index import TopicLabels, index_source
from app.features.search.models import Chunk
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import PAGE, FakeLLM


class CountingLLM:
    """只計數呼叫次數的假 LLM，不連網路。"""

    def __init__(self) -> None:
        self.calls = 0

    def extract(self, _prompt: str, _schema: type[Any]) -> TopicLabels:
        self.calls += 1
        return TopicLabels(items=[])


class FakeEmbedder:
    """假的向量模型：每段文字回傳固定 1536 維向量。"""

    model_id = "fake-embedder"

    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        return [[0.1] * EMBEDDING_DIMENSIONS for _ in items]


def test_index_source_skips_topic_labeling(tmp_path: Path) -> None:
    """ADR-126：建立段落索引時不再呼叫 AI 標記主題，新段落的 topics 為空清單。"""
    session = SessionLocal()
    try:
        source = Source(name="Test no topics", url="https://test-no-topics.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        html_file = tmp_path / "page.html"
        html_file.write_text(
            "<html><body><h2>Scholarships</h2><p>Master scholarship covers full tuition fees.</p></body></html>",
            encoding="utf-8",
        )
        now = datetime.now(UTC)
        session.add(
            Snapshot(
                source_id=source.id,
                url=source.url,
                fetched_at=now,
                seen_at=now,
                content_hash="c" * 64,
                file_path=str(html_file),
                http_status=200,
                etag=None,
                last_modified=None,
            )
        )
        session.flush()

        llm: Any = CountingLLM()
        embedder: Any = FakeEmbedder()
        index_source(session, llm, embedder, source)

        chunks = session.scalars(select(Chunk).where(Chunk.source_id == source.id)).all()
        assert len(chunks) >= 1
        assert llm.calls == 0
        assert all(chunk.topics == [] for chunk in chunks)
    finally:
        session.rollback()
        session.close()


def test_reuse_summary_when_quotes_remain_in_new_page(tmp_path: Path) -> None:
    """重抽時，若既有獎學金說明的原文引用仍在新版網頁找得到，就直接沿用，不再花錢重寫。"""
    session = SessionLocal()
    try:
        source = Source(name="Test reuse summary", url="https://test-reuse-summary.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        t0 = datetime.now(UTC) - timedelta(days=2)
        quote = "The Test Foundation offers 20 scholarships"

        def add_page(tag: str, html: str, digest: str, at: datetime) -> None:
            path = tmp_path / f"{tag}.html"
            path.write_text(html, encoding="utf-8")
            session.add(Snapshot(
                source_id=source.id, url=source.url, fetched_at=at, seen_at=at,
                content_hash=digest, file_path=str(path), http_status=200, etag=None, last_modified=None,
            ))
            session.flush()

        add_page("a", PAGE.replace("</body>", f"<p>{quote}.</p><p>Deadline: 12 February 2027.</p></body>"), "a" * 64, t0)
        fake_llm: Any = FakeLLM()
        extract_source(session, fake_llm, source)
        row = session.scalars(select(Scholarship).where(Scholarship.source_id == source.id, Scholarship.key == MAIN_KEY)).one()
        saved_summary = [{"text": "提供 20 個名額。", "evidence": quote, "status": "supported"}]
        row.extracted = {**row.extracted, "summary_from": summary.SUMMARY_VERSION, "summary": saved_summary}
        session.flush()

        # 情境 A：截止日改了觸發重抽，但說明引用的原句仍在新版網頁中 → 沿用舊說明，summarize_source 不呼叫 AI
        add_page(
            "b",
            PAGE.replace("</body>", f"<p>{quote}.</p><p>Deadline: 26 February 2027.</p></body>"),
            "b" * 64,
            t0 + timedelta(days=1),
        )
        extract_source(session, fake_llm, source)
        assert row.extracted.get("summary_from") == summary.SUMMARY_VERSION
        assert row.extracted.get("summary") == saved_summary
        counting: Any = CountingLLM()
        assert summary.summarize_source(session, counting, source.id) == 0
        assert counting.calls == 0

        # 情境 B：把原句從網頁移除並重抽 → 不能沿用，應清空舊 summary_from 讓後續補做
        add_page(
            "c",
            PAGE.replace("</body>", "<p>New programme terms.</p><p>Deadline: 26 February 2027.</p></body>"),
            "c" * 64,
            t0 + timedelta(days=2),
        )
        extract_source(session, fake_llm, source)
        assert "summary_from" not in row.extracted
    finally:
        session.rollback()
        session.close()
