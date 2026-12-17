"""讀寫快照的模組都要經過插座（ADR-155）：檔案只在（假的）GCS 時也能做事，雲端沒有本機的快照資料夾。

真的資料庫，交易裡跑完就復原。
"""

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.fetch.base import FetchResult
from app.core.storage import gcs
from app.features.costs.models import LLMCall
from app.features.scholarships import extract, pdfs, replay
from app.features.scholarships.models import EMBEDDING_DIMENSIONS, main_of
from app.features.scholarships.schemas import Outline
from app.features.search import index
from app.features.search.models import Chunk
from app.features.sources import catalogue, fetch
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from app.shared.settings import settings
from tests.fake_gcs import FakeBucket
from tests.test_extract_build import PAGE, FakeLLM
from tests.test_merge import section

URL = "https://test-snapshot-store.example/"


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> FakeBucket:
    """設定成用 GCS，bucket 是假的。"""
    fake = FakeBucket()
    monkeypatch.setattr(gcs, "open_bucket", lambda name: fake)
    monkeypatch.setattr(settings, "snapshot_backend", "gcs")
    monkeypatch.setattr(settings, "gcs_snapshot_bucket", "test-bucket")
    return fake


@pytest.fixture
def session() -> Iterator[Session]:
    with SessionLocal() as opened:
        yield opened
        opened.rollback()


def new_source(session: Session, url: str = URL) -> Source:
    source = Source(name="Test snapshot store", url=url, kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    return source


def add_snapshot(session: Session, source: Source, key: str, digest: str = "a" * 64) -> Snapshot:
    now = datetime.now(UTC)
    snapshot = Snapshot(source_id=source.id, url=source.url, fetched_at=now, seen_at=now, content_hash=digest,
                        file_path=key, http_status=200, etag=None, last_modified=None)
    session.add(snapshot)
    session.flush()
    return snapshot


@contextmanager
def without_local_files() -> Iterator[None]:
    """裡面的程式去讀本機檔案就算失敗（檔案只在 GCS，本機一定讀不到）。"""
    try:
        yield
    except FileNotFoundError as error:
        pytest.fail(f"還在直接讀本機的快照資料夾：{error.filename}")


class OnePage:
    """假的網站：只有一頁。"""

    def get(self, url: str, *, etag: str | None = None, last_modified: str | None = None) -> FetchResult:
        return FetchResult(url, 200, b"<html><body><p>Grant</p></body></html>", "text/html; charset=utf-8", None, None)


def test_fetch_saves_the_page_in_the_store(session: Session, bucket: FakeBucket, tmp_path: Path) -> None:
    source = new_source(session)
    fetch.fetch_source(session, OnePage(), source)
    key = session.scalars(select(Snapshot.file_path).where(Snapshot.source_id == source.id)).one()
    assert bucket.objects == {key: b"<html><body><p>Grant</p></body></html>"}
    assert bucket.content_types[key] == "text/html; charset=utf-8"
    assert key.startswith(f"{source.id}/")  # 資料庫照舊存相對路徑
    assert not (tmp_path / key).exists()


def card(name: str, url: str) -> bytes:
    return (f'<html><body><h2>Projects (1)</h2><article class="ecl-card"><div class="ecl-content-block__title">'
            f'<a href="{url}">{name}</a></div></article></body></html>').encode()


def test_catalogue_reads_its_pages_from_the_store(
    session: Session, bucket: FakeBucket, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(catalogue, "CATALOGUE_URL", URL)
    source = new_source(session)
    add_snapshot(session, source, "cat/page.html")
    bucket.objects["cat/page.html"] = card("Test New Programme", "https://test-new-programme.example/")
    with without_local_files():
        catalogue.import_programmes(session)
    added = session.scalars(select(Source.url).where(Source.parent_id == source.id)).all()
    assert added == ["https://test-new-programme.example/"]


def one_page_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class PdfLLM:
    """假的 AI：轉錄 PDF 時回一段固定的文字，並數轉錄了幾次（每次轉錄都要花錢）。"""

    def __init__(self) -> None:
        self.transcribed = 0

    def read_pdf(self, prompt: str, pdf: bytes) -> str:
        self.transcribed += 1
        return "# Guide\n\nFull tuition for Master students."

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        if schema is Outline:
            return Outline(name="Guide", name_zh=None, provider=None, category_names=[])
        return section()


def test_transcribe_keeps_the_transcript_in_the_store_and_pays_only_once(session: Session, bucket: FakeBucket) -> None:
    snapshot = add_snapshot(session, new_source(session), "pdf/guide.pdf")
    bucket.objects["pdf/guide.pdf"] = one_page_pdf()
    llm = PdfLLM()
    with without_local_files():
        extract.extract_pdf(llm, snapshot)
        extract.extract_pdf(llm, snapshot)  # 第二次：轉錄稿已經在 GCS，不再呼叫 AI
    assert llm.transcribed == 1
    # 檔名不能變：舊的轉錄稿上傳後才接得上，不用重新付費轉錄
    assert sorted(bucket.objects) == ["pdf/guide.pdf", "pdf/guide.pdf.transcribe-1.json"]


def test_extract_reads_the_old_and_new_page_from_the_store(session: Session, bucket: FakeBucket) -> None:
    source = new_source(session)
    add_snapshot(session, source, "web/old.html", digest="a" * 64)
    bucket.objects["web/old.html"] = PAGE.encode()
    with without_local_files():
        extract.extract_source(session, FakeLLM(), source)
        # 只多了和獎學金無關的一段：要讀新舊兩版才判斷得出來，所以不再呼叫 AI（ADR-079）
        add_snapshot(session, source, "web/new.html", digest="b" * 64)
        bucket.objects["web/new.html"] = PAGE.replace("</body>", "<h1>Campus</h1><p>Map and parking.</p></body>").encode()
        llm = FakeLLM()
        extract.extract_source(session, llm, source)
    row = session.scalars(main_of(source.id)).one()
    assert row.extracted["meta"]["snapshots"] == ["b" * 64]
    assert llm.calls == 0


def test_pdfs_finds_links_on_pages_in_the_store(session: Session, bucket: FakeBucket) -> None:
    source = new_source(session)
    add_snapshot(session, source, "web/page.html")
    bucket.objects["web/page.html"] = b'<html><body><a href="/guide.pdf">Guide</a></body></html>'
    with without_local_files():
        links = pdfs.pdf_links(session, source)
    assert [link.url for link in links] == [f"{URL}guide.pdf"]


class FakeEmbedder:
    model_id = "fake-embedder"

    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        return [[0.1] * EMBEDDING_DIMENSIONS for _ in items]


@pytest.mark.parametrize(
    ("objects", "expected"),
    [
        ({"doc/a.html": b"<html><body><p>Web text.</p></body></html>"}, ["Web text."]),
        ({"doc/a.pdf": b"%PDF", "doc/a.pdf.transcribe-1.json": b'["Transcript text."]'}, ["Transcript text."]),
        ({"doc/a.pdf": b"%PDF"}, []),  # 還沒有轉錄稿：跳過，不出錯
    ],
)
def test_index_reads_pages_and_transcripts_from_the_store(
    session: Session, bucket: FakeBucket, objects: dict[str, bytes], expected: list[str]
) -> None:
    source = new_source(session)
    add_snapshot(session, source, next(iter(objects)))
    bucket.objects |= objects
    with without_local_files():
        index.index_source(session, PdfLLM(), FakeEmbedder(), source)
    assert session.scalars(select(Chunk.text).where(Chunk.source_id == source.id)).all() == expected


def test_replay_reads_past_pages_from_the_store(
    session: Session, bucket: FakeBucket, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = new_source(session)
    add_snapshot(session, source, "web/old.html", digest="a" * 64).fetched_at = datetime.now(UTC) - timedelta(days=3)
    add_snapshot(session, source, "web/new.html", digest="b" * 64)
    bucket.objects |= {"web/old.html": b"<p>Deadline 1 March</p>", "web/new.html": b"<p>Deadline 1 April</p>"}
    session.add(LLMCall(feature="extract", model="fake", input_tokens=0, output_tokens=0, cost_usd=0, source_id=source.id))
    session.flush()
    monkeypatch.setattr(replay, "SessionLocal", lambda: nullcontext(session))  # 看得到還沒提交的測試資料
    monkeypatch.setattr("sys.argv", ["replay", "--rule", "lines", "--days", "1"])
    replay.main()
    assert "文字有變：照舊重抽：1" in capsys.readouterr().out
