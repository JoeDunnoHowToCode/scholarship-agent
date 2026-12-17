"""快照檔案的插座（ADR-155）：功能模組只認 key，不管檔案放在本機還是 GCS。"""

from typing import Protocol


class SnapshotStore(Protocol):
    """key 就是 snapshots.file_path，例如 89/20261107T031500Z_ab12cd34ef56.html。"""

    def read_bytes(self, key: str) -> bytes:
        """沒有這個檔案就丟出 FileNotFoundError。"""
        ...

    def write_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None: ...

    def exists(self, key: str) -> bool: ...
