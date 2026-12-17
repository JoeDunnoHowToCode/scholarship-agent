"""快照上傳腳本（ADR-155）：只補缺少的檔案、不覆蓋遠端、核對每個檔案的雜湊。"""

from pathlib import Path

import pytest

from app.core.storage import gcs
from app.shared.settings import settings
from scripts import sync_snapshots
from tests.fake_gcs import FakeBucket


@pytest.fixture
def bucket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeBucket:
    """本機有 89/a.html 與 89/b.pdf 兩個快照；遠端一開始是空的。"""
    (tmp_path / "89").mkdir()
    (tmp_path / "89/a.html").write_bytes(b"page")
    (tmp_path / "89/b.pdf").write_bytes(b"pdf")
    (tmp_path / ".DS_Store").write_bytes(b"mac")  # macOS 自動產生的檔案，不是快照
    fake = FakeBucket()
    monkeypatch.setattr(gcs, "open_bucket", lambda name: fake)
    monkeypatch.setattr(settings, "gcs_snapshot_bucket", "test-bucket")
    monkeypatch.setattr(settings, "gcs_snapshot_prefix", "snapshots")
    return fake


def test_sync_uploads_only_what_is_missing(
    tmp_path: Path, bucket: FakeBucket, capsys: pytest.CaptureFixture[str]
) -> None:
    bucket.objects["snapshots/89/a.html"] = b"page"  # 上次已經傳過
    assert sync_snapshots.main(["--snapshot-dir", str(tmp_path)]) == 0
    assert bucket.objects == {"snapshots/89/a.html": b"page", "snapshots/89/b.pdf": b"pdf"}
    assert bucket.content_types == {"snapshots/89/b.pdf": "application/pdf"}  # 只有這次傳的
    assert "上傳 1 個" in capsys.readouterr().out


def test_sync_never_overwrites_a_different_remote_file(
    tmp_path: Path, bucket: FakeBucket, capsys: pytest.CaptureFixture[str]
) -> None:
    bucket.objects["snapshots/89/a.html"] = b"other"
    assert sync_snapshots.main(["--snapshot-dir", str(tmp_path)]) == 1
    assert bucket.objects["snapshots/89/a.html"] == b"other"
    assert "89/a.html" in capsys.readouterr().out  # 說出是哪一個，才能去查


def test_verify_fails_on_a_missing_file_and_uploads_nothing(tmp_path: Path, bucket: FakeBucket) -> None:
    bucket.objects["snapshots/89/a.html"] = b"page"
    assert sync_snapshots.main(["--verify", "--snapshot-dir", str(tmp_path)]) == 1
    assert list(bucket.objects) == ["snapshots/89/a.html"]
