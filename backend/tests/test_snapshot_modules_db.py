"""讀寫快照的模組都要經過插座（ADR-155）：檔案只在（假的）GCS 時也能做事，雲端沒有本機的快照資料夾。

真的資料庫，交易裡跑完就復原。
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.fetch.base import FetchResult
from app.core.storage import gcs
from app.features.sources import catalogue, fetch
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from app.shared.settings import settings
from tests.fake_gcs import FakeBucket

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
