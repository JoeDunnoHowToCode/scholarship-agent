"""全部測試共用的設定。"""

from pathlib import Path

import pytest

from app.features.sources import fetch


@pytest.fixture(autouse=True)
def snapshots_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """快照資料夾換成這個測試自己的暫存資料夾：不讀也不寫真的 backend/data/snapshots/。"""
    monkeypatch.setattr(fetch, "SNAPSHOT_DIR", tmp_path)
