"""把公開的獎學金資料同步到雲端資料庫（issue #178、ADR-170）：Mac 是唯一的真實資料庫，雲端只有公開、唯讀的一份。"""

from dataclasses import dataclass, field

from sqlalchemy import Engine


class PublishError(Exception):
    """同步沒有做。訊息會寫進每日報告，不可以有連線網址。"""


@dataclass(frozen=True)
class TableDiff:
    name: str
    local: int
    cloud: int
    added: int
    changed: int
    removed: int


@dataclass(frozen=True)
class Report:
    visible_local: int = 0
    visible_cloud: int = 0
    tables: list[TableDiff] = field(default_factory=list)


@dataclass(frozen=True)
class Rule:
    """一張表怎麼送：send 照原樣送；fixed 不送真的值、改放固定內容（雲端不能是空的欄位）；clear 不送，雲端是空的。"""

    send: tuple[str, ...]
    clear: tuple[str, ...] = ()
    fixed: dict[str, str] = field(default_factory=dict)


SENT: dict[str, Rule] = {}
NOT_SENT: tuple[str, ...] = ()


def publish(local: Engine, cloud: Engine, *, apply: bool, force: bool = False) -> Report:
    return Report()
