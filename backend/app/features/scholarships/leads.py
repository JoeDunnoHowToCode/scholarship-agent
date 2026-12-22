"""人工找官網的名單（issue #138，docs/scholarship-scope-plan.md 的 PR 3）：把找到的官網加成正式來源。

名單是 data/leads/*.csv，由 Claude 從提到獎學金的網頁上的連結找出來、使用者審過。

用法：
  uv run python -m app.features.scholarships.leads add data/leads/2026-12.csv --dry-run  # 只印筆數與預估費用
  uv run python -m app.features.scholarships.leads add data/leads/2026-12.csv            # 真的加（之後抽取會花錢）
  uv run python -m app.features.scholarships.leads missing                               # 名單裡還沒有的提及
"""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.features.scholarships.dedup import normalize_name, normalize_url
from app.features.scholarships.models import (
    MAIN_KEY,
    Scholarship,
    ScholarshipStatus,
)
from app.features.sources.models import (
    Discovery,
    FetchMethod,
    Source,
    SourceKind,
    SourceStatus,
)
from app.shared.db import SessionLocal

LEADS_DIR = Path(__file__).resolve().parents[3] / "data" / "leads"

# 一個新來源第一次抽取的平均費用（新台幣）：2026-12-21 實測 395 個新來源第一天的 llm_calls
COST_HTML = 0.41
COST_PDF = 6.21

# 結果的意思見計畫的表；只有 added 會加成來源
RESULTS = frozenset({"added", "linked", "no_link", "mismatch", "not_eligible", "fetch_failed"})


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

    @property
    def is_pdf(self) -> bool:
        return self.official_url.lower().endswith(".pdf")


def read(path: Path) -> list[Lead]:
    with path.open(encoding="utf-8", newline="") as file:
        return [Lead(source_id=int(row.pop("source_id")), **row) for row in csv.DictReader(file)]


def to_add(session: Session, leads: list[Lead]) -> list[Lead]:
    """名單裡可以加成來源的：結果是 added，而且不是別的方式加過的來源（包括已排除、已停用的，那些不動）。"""
    others = session.scalars(select(Source.url).where(Source.discovery != Discovery.LEAD))
    taken = {normalize_url(url) for url in others}
    return [lead for lead in leads if lead.result == "added" and normalize_url(lead.official_url) not in taken]


def add(session: Session, leads: list[Lead]) -> None:
    """加成正式來源。網址已存在就只更新名稱等欄位（upsert），重跑不會重複。呼叫的人負責 commit。"""
    for lead in to_add(session, leads):
        changes = {"name": lead.name, "kind": SourceKind(lead.kind), "country": lead.country}
        session.execute(
            insert(Source)
            .values(
                url=lead.official_url, discovery=Discovery.LEAD, status=SourceStatus.APPROVED,
                fetch_method=FetchMethod.PDF if lead.is_pdf else FetchMethod.HTML, **changes,
            )
            .on_conflict_do_update(index_elements=[Source.url], set_=changes)
        )


def run(session: Session, leads: list[Lead], dry_run: bool) -> list[str]:
    """算出要新增哪些來源與預估費用，回傳要印的文字；dry_run 時不寫入。呼叫的人負責 commit。"""
    known = set(session.scalars(select(Source.url).where(Source.discovery == Discovery.LEAD)))
    new = [lead for lead in to_add(session, leads) if lead.official_url not in known]
    pdfs = sum(lead.is_pdf for lead in new)
    cost = (len(new) - pdfs) * COST_HTML + pdfs * COST_PDF
    if not dry_run:
        add(session, leads)
    return [
        f"{'（dry-run，沒有寫入）' if dry_run else ''}要新增 {len(new)} 個來源（一般網頁 {len(new) - pdfs}、PDF {pdfs}）",
        f"預估第一次抽取費用：NT${cost:.2f}（一般網頁平均 NT${COST_HTML}、PDF 平均 NT${COST_PDF}）",
        *(f"  {lead.name}｜{lead.official_url}" for lead in new),
    ]


def missing(session: Session, leads: list[Lead]) -> list[tuple[str, str]]:
    """資料庫有、名單裡還沒有的（網頁, 名稱）：還沒指到官網的線索卡，加上主角頁提到的其他獎學金。

    同一頁已有同名封存卡的提及不列（計畫「範圍外」）。
    """
    listed = {(lead.source_id, normalize_name(lead.name)) for lead in leads}
    rows = session.execute(select(Scholarship, Source.url).join(Source, Scholarship.source_id == Source.id)).tuples().all()
    status: dict[tuple[int, str], set[str]] = {}  # （來源, 名稱）→ 同名卡的狀態
    for row, _ in rows:
        for name in {row.key, normalize_name(row.name)}:
            status.setdefault((row.source_id or 0, name), set()).add(row.status)

    found: set[tuple[str, str]] = set()
    for row, url in rows:
        if row.status == ScholarshipStatus.ARCHIVED:
            continue
        names = [row.name] if row.off_site and row.duplicate_of is None else []
        if row.key == MAIN_KEY:
            others = [other["name"] for other in row.extracted.get("other_scholarships") or []]
            archived = {ScholarshipStatus.ARCHIVED.value}
            names += [name for name in others if status.get((row.source_id or 0, normalize_name(name))) != archived]
        found |= {(url, name) for name in names if (row.source_id, normalize_name(name)) not in listed}
    return sorted(found)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    add_command = commands.add_parser("add", help="把名單的 added 加成正式來源")
    add_command.add_argument("csv", type=Path)
    add_command.add_argument("--dry-run", action="store_true", help="只印筆數與預估費用，不寫入")
    commands.add_parser("missing", help="列出名單裡還沒有的提及")
    args = parser.parse_args()
    with SessionLocal() as session, session.begin():
        if args.command == "add":
            print("\n".join(run(session, read(args.csv), args.dry_run)))
        else:
            rows = missing(session, [lead for path in sorted(LEADS_DIR.glob("*.csv")) for lead in read(path)])
            print(f"名單裡還沒有的提及：{len(rows)} 個")
            print("\n".join(f"  {name}｜{url}" for url, name in rows))


if __name__ == "__main__":
    main()
