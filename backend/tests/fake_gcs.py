"""假的 GCS bucket：只模仿我們用到的方法，測試就不用連 Google（外部邊界才用假的）。"""

import base64
import hashlib
from dataclasses import dataclass, field

from google.api_core.exceptions import NotFound, PreconditionFailed


@dataclass
class FakeBlob:
    bucket: "FakeBucket"
    name: str

    @property
    def md5_hash(self) -> str:
        return base64.b64encode(hashlib.md5(self.bucket.objects[self.name]).digest()).decode()

    def exists(self) -> bool:
        return self.name in self.bucket.objects

    def download_as_bytes(self) -> bytes:
        if not self.exists():
            raise NotFound(self.name)
        return self.bucket.objects[self.name]

    def upload_from_string(self, data: bytes, content_type: str, if_generation_match: int | None = None) -> None:
        # 真的 GCS：if_generation_match=0 代表「還沒有這個物件才寫」，已經有就回 412
        if if_generation_match == 0 and self.exists():
            raise PreconditionFailed(self.name)
        self.bucket.objects[self.name] = data
        self.bucket.content_types[self.name] = content_type


@dataclass
class FakeBucket:
    objects: dict[str, bytes] = field(default_factory=dict)
    content_types: dict[str, str] = field(default_factory=dict)

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self, name)

    def list_blobs(self, prefix: str | None = None) -> list[FakeBlob]:
        return [FakeBlob(self, name) for name in sorted(self.objects) if name.startswith(prefix or "")]
