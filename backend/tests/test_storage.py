"""快照的插座（ADR-155）：本機資料夾與 GCS 兩種轉接頭，行為要一樣。"""

from pathlib import Path

import pytest

from app.core.storage import gcs, local
from app.features.sources import fetch
from app.shared.settings import Settings, settings
from tests.fake_gcs import FakeBucket

KEY = "89/20261107T031500Z_ab12cd34ef56.html"


def test_local_store_reads_back_what_it_wrote(tmp_path: Path) -> None:
    store = local.LocalSnapshotStore(tmp_path)
    assert not store.exists(KEY)
    store.write_bytes(KEY, b"<html>")  # 來源的子資料夾還不存在，要自己建
    assert store.exists(KEY)
    assert store.read_bytes(KEY) == b"<html>"
    assert (tmp_path / KEY).read_bytes() == b"<html>"  # 位置和以前一樣，舊快照才讀得到


def test_local_store_raises_file_not_found_for_a_missing_key(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        local.LocalSnapshotStore(tmp_path).read_bytes(KEY)


@pytest.mark.parametrize("key", ["../secret.env", "89/../../secret.env", "/etc/hosts"])
def test_local_store_refuses_keys_outside_its_folder(tmp_path: Path, key: str) -> None:
    root = tmp_path / "snapshots"
    (tmp_path / "secret.env").write_text("TOKEN=x")
    store = local.LocalSnapshotStore(root)
    with pytest.raises(ValueError):
        store.read_bytes(key)
    with pytest.raises(ValueError):
        store.write_bytes(key, b"overwritten")
    assert (tmp_path / "secret.env").read_text() == "TOKEN=x"


def test_gcs_store_reads_back_what_it_wrote_under_its_prefix() -> None:
    bucket = FakeBucket()
    store = gcs.GcsSnapshotStore(bucket, prefix="snapshots")
    assert not store.exists(KEY)
    store.write_bytes(KEY, b"<html>", content_type="text/html; charset=utf-8")
    assert store.exists(KEY)
    assert store.read_bytes(KEY) == b"<html>"
    assert bucket.objects == {f"snapshots/{KEY}": b"<html>"}
    assert bucket.content_types == {f"snapshots/{KEY}": "text/html; charset=utf-8"}


def test_gcs_store_without_a_prefix_uses_the_key_as_is() -> None:
    bucket = FakeBucket()
    gcs.GcsSnapshotStore(bucket).write_bytes(KEY, b"x")
    assert list(bucket.objects) == [KEY]


def test_gcs_store_raises_file_not_found_for_a_missing_key() -> None:
    with pytest.raises(FileNotFoundError):  # 和本機一樣，呼叫的人不用認得 Google 的例外
        gcs.GcsSnapshotStore(FakeBucket()).read_bytes(KEY)


def test_factory_uses_the_local_folder_by_default(tmp_path: Path) -> None:
    assert Settings.model_fields["snapshot_backend"].default == "local"
    fetch.snapshot_store().write_bytes(KEY, b"x")
    assert (tmp_path / KEY).read_bytes() == b"x"


def test_factory_uses_the_configured_bucket_and_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    buckets = {"my-bucket": FakeBucket()}
    monkeypatch.setattr(gcs, "open_bucket", buckets.__getitem__)
    monkeypatch.setattr(settings, "snapshot_backend", "gcs")
    monkeypatch.setattr(settings, "gcs_snapshot_bucket", "my-bucket")
    monkeypatch.setattr(settings, "gcs_snapshot_prefix", "snapshots")
    fetch.snapshot_store().write_bytes(KEY, b"x")
    assert list(buckets["my-bucket"].objects) == [f"snapshots/{KEY}"]
    assert not (tmp_path / KEY).exists()


def test_factory_refuses_gcs_without_a_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    # 不能默默退回本機：雲端的硬碟每次重開就清空，快照會不見
    monkeypatch.setattr(settings, "snapshot_backend", "gcs")
    monkeypatch.setattr(settings, "gcs_snapshot_bucket", None)
    with pytest.raises(RuntimeError, match="GCS_SNAPSHOT_BUCKET"):
        fetch.snapshot_store()
