"""架構瘦身第一層資料庫測試（ADR-126 停止 AI 主題標記）：在交易裡跑完就復原。"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.features.scholarships.models import EMBEDDING_DIMENSIONS
from app.features.search.index import TopicLabels, index_source
from app.features.search.models import Chunk
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal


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
