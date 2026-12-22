"""人工找官網的名單（issue #138，docs/scholarship-scope-plan.md 的 PR 3）：把找到的官網加成正式來源。

名單是 data/leads/*.csv，由 Claude 從提到獎學金的網頁上的連結找出來、使用者審過。
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.features.scholarships.dedup import normalize_url
from app.features.sources.models import (
    Discovery,
    FetchMethod,
    Source,
    SourceKind,
    SourceStatus,
)


@dataclass(frozen=True)
class Lead:
    """名單的一列：在哪一頁看到、叫什麼、用到的連結、官網、結果與理由。"""

    source_id: int
    page_url: str
    name: str
    link_url: str
    official_url: str
    result: str
    kind: str  # 只有 added 要填：官網的類型（SourceKind）
    country: str  # 只有 added 要填：英文國名
    reason: str


def read(path: Path) -> list[Lead]:
    with path.open(encoding="utf-8", newline="") as file:
        return [Lead(**{**row, "source_id": int(row["source_id"])}) for row in csv.DictReader(file)]


def to_add(session: Session, leads: list[Lead]) -> list[Lead]:
    """名單裡可以加成來源的：結果是 added，而且不是別的方式加過的來源（包括已排除、已停用的，那些不動）。"""
    others = session.scalars(select(Source.url).where(Source.discovery != Discovery.LEAD))
    taken = {normalize_url(url) for url in others}
    return [lead for lead in leads if lead.result == "added" and normalize_url(lead.official_url) not in taken]


def add(session: Session, leads: list[Lead]) -> None:
    """加成正式來源。網址已存在就只更新名稱等欄位（upsert），重跑不會重複。呼叫的人負責 commit。"""
    for lead in to_add(session, leads):
        changes = {"name": lead.name, "kind": SourceKind(lead.kind), "country": lead.country}
        is_pdf = lead.official_url.lower().endswith(".pdf")
        session.execute(
            insert(Source)
            .values(
                url=lead.official_url, discovery=Discovery.LEAD, status=SourceStatus.APPROVED,
                fetch_method=FetchMethod.PDF if is_pdf else FetchMethod.HTML, **changes,
            )
            .on_conflict_do_update(index_elements=[Source.url], set_=changes)
        )
