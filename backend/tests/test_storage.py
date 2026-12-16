"""快照的插座（ADR-155）：本機資料夾與 GCS 兩種轉接頭，行為要一樣。"""

from pathlib import Path

import pytest

from app.core.storage import local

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
