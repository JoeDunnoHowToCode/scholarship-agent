"""本機資料夾的快照轉接頭（ADR-155）：預設用這個。"""

from pathlib import Path


class LocalSnapshotStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        # resolve 會算掉 ".."；算完不在快照資料夾裡就拒絕，避免讀寫到 .env 之類的檔案（路徑穿越）
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError(f"快照路徑跑出快照資料夾：{key}")
        return path

    def read_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def write_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        # content_type 只有 GCS 用得到，本機檔案看副檔名
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()
