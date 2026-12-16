"""Google Cloud Storage 的快照轉接頭（ADR-155）。"""

from functools import lru_cache
from importlib import import_module
from typing import Any

from google.api_core.exceptions import NotFound


@lru_cache  # 同一個程序只連一次，不用每讀一個檔案就重新登入
def open_bucket(name: str) -> Any:
    """連到 bucket；登入憑證由 Google 的套件自己找（本機的 gcloud 登入，或雲端的服務帳號）。"""
    # google-cloud-storage 沒有附型別，直接 import 過不了 mypy strict，所以用 import_module 當成 Any
    return import_module("google.cloud.storage").Client().bucket(name)


def object_prefix(prefix: str) -> str:
    """設定的 prefix 補成資料夾的樣子：snapshots → snapshots/；空白就是沒有 prefix。"""
    return f"{prefix.strip('/')}/" if prefix.strip("/") else ""


class GcsSnapshotStore:
    def __init__(self, bucket: Any, prefix: str = "") -> None:
        self._bucket = bucket
        self._prefix = object_prefix(prefix)

    def _blob(self, key: str) -> Any:
        return self._bucket.blob(self._prefix + key)

    def read_bytes(self, key: str) -> bytes:
        try:
            return bytes(self._blob(key).download_as_bytes())
        except NotFound as error:
            raise FileNotFoundError(key) from error  # 和本機讀不到檔案時一樣

    def write_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        self._blob(key).upload_from_string(data, content_type=content_type or "application/octet-stream")

    def exists(self, key: str) -> bool:
        return bool(self._blob(key).exists())
