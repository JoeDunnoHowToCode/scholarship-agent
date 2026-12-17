"""EACEA Erasmus Mundus 目錄頁解析（ADR-031：固定格式的清單頁 → 學程名稱與網址）。

用法：uv run python -m app.features.sources.catalogue（先跑 fetch 抓下目錄）
"""

import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.features.scholarships.dedup import normalize_url
from app.features.sources.fetch import latest_snapshot, snapshot_store
from app.features.sources.models import Discovery, Snapshot, Source, SourceKind
from app.features.sources.seed import SEEDS
from app.shared.db import SessionLocal

# 歐盟的專案介紹頁：每張卡片都可能附上，但它不是學程官網
PROJECT_PAGE_HOST = "erasmus-plus.ec.europa.eu"
CATALOGUE_URL = SEEDS[0]["url"]  # 種子裡的 EACEA 目錄


@dataclass(frozen=True)
class CatalogueEntry:
    """目錄裡的一個學程：名稱與官網網址。"""

    name: str
    url: str


def parse_catalogue(html: str) -> list[CatalogueEntry]:
    """每張 <article class="ecl-card"> 是一個學程，依頁面順序取出名稱與網址。"""
    entries: list[CatalogueEntry] = []
    for card in BeautifulSoup(html, "html.parser").find_all("article", class_="ecl-card"):
        title = card.find("div", class_="ecl-content-block__title")
        if title is None:
            continue
        # get_text 會連換行一起取出；split + join 把連續空白收成一格
        name = " ".join(title.get_text().split())
        link = title.find("a", href=True)
        url = str(link["href"]) if link else _homepage_in_description(card)
        if url is None:
            continue
        entries.append(CatalogueEntry(name=name, url=url))
    return entries


def catalogue_total(html: str) -> int | None:
    """讀標題「Projects(218)」裡的學程總數，之後可拿來檢查漏抓；找不到就回傳 None。"""
    for heading in BeautifulSoup(html, "html.parser").find_all("h2"):
        # \s* 允許括號前後有空白，例如 "Projects (218)"
        match = re.fullmatch(r"Projects\s*\(\s*(\d+)\s*\)", heading.get_text().strip())
        if match:
            return int(match.group(1))
    return None


def _homepage_in_description(card: Tag) -> str | None:
    """少數卡片標題沒有連結，官網網址寫在說明文字裡；跳過歐盟專案頁，取第一個其他連結。"""
    description = card.find("div", class_="ecl-content-block__description")
    if description is None:
        return None
    for link in description.find_all("a", href=True):
        url = str(link["href"])
        if urlsplit(url).hostname != PROJECT_PAGE_HOST:
            return url
    return None


def same_site(session: Session, url: str) -> Source | None:
    """網址正規化後相同的來源（總檢查 A3）：只差 http／https、www、結尾的 / 都算同一個。
    目錄有時把同一個學程列兩次，網址只差這些（例如 http://www.fipdes.eu/ 和 https://www.fipdes.eu/）。"""
    target = normalize_url(url)
    host = urlsplit(target).hostname or ""
    # 先用主機名稱縮小範圍，再在 Python 裡比正規化後的網址
    candidates = session.scalars(select(Source).where(Source.url.ilike(f"%{host}%")).order_by(Source.id))
    return next((source for source in candidates if normalize_url(source.url) == target), None)


def upsert_programme(session: Session, catalogue_id: int, entry: CatalogueEntry, listed: set[str]) -> str:
    """寫入目錄裡的一個學程，回傳 added（新增）、kept（已有）、moved（學程換了網址，更新原本那一筆）。

    listed 是這次目錄裡所有學程的網址。學程換網址時，目錄只會列新網址；
    以前用網址分辨學程，會新增一筆、舊的那筆一直抓不到（11-08 的 SERP），現在以目錄為準直接改網址（11-09 使用者選 D）。
    """
    existing = same_site(session, entry.url)
    if existing is not None:
        existing.name, existing.parent_id = entry.name, catalogue_id  # 不動抓取狀態（例如需人工的原因）
        return "kept"
    # 同名（不分大小寫）、網址已經不在目錄裡的目錄來源：就是同一個學程換了網址；同名的不只一個就不猜，照舊新增
    twins = session.scalars(
        select(Source).where(
            Source.parent_id == catalogue_id,
            func.lower(Source.name) == entry.name.lower(),
            Source.url.not_in(listed),
        )
    ).all()
    if len(twins) == 1:
        moved = twins[0]
        moved.url, moved.name = entry.url, entry.name
        # 換了網址：失敗紀錄歸零，回到每天檢查
        moved.fail_days, moved.last_failed_on, moved.unreachable_since, moved.last_error = 0, None, None, None
        session.flush()
        return "moved"
    session.add(Source(
        name=entry.name, url=entry.url,
        kind=SourceKind.UNIVERSITY,  # Erasmus Mundus 學程由多所大學合辦
        parent_id=catalogue_id, discovery=Discovery.CATALOGUE,
    ))
    session.flush()
    return "added"


def import_programmes(session: Session) -> None:
    """讀 EACEA 目錄每一頁最新的快照，把學程寫成子來源（以網址 upsert，重跑不會重複）。"""
    catalogue = session.scalars(select(Source).where(Source.url == CATALOGUE_URL)).one()
    urls = session.scalars(
        select(Snapshot.url).where(Snapshot.source_id == catalogue.id).distinct()
    ).all()
    entries: dict[str, CatalogueEntry] = {}
    total = None
    for url in urls:
        latest = latest_snapshot(session, catalogue.id, url)
        if latest is None:
            continue
        html = snapshot_store().read_bytes(latest.file_path).decode("utf-8")
        total = total or catalogue_total(html)
        for entry in parse_catalogue(html):
            entries.setdefault(entry.url, entry)

    outcomes: Counter[str] = Counter()
    for entry in entries.values():
        outcomes[upsert_programme(session, catalogue.id, entry, set(entries))] += 1
    if outcomes["moved"]:
        print(f"目錄裡有 {outcomes['moved']} 個學程換了網址，已更新原本的來源")
    print(f"解析出 {len(entries)} 個學程（{len(urls)} 頁）；頁面寫的總數：{total}")
    if total != len(entries):
        # ADR-031：EACEA 改版時要能發現解析器壞掉
        print(f"warning  解析數和頁面總數不同，解析器可能需要修正：{len(entries)} ≠ {total}")


def main() -> None:
    with SessionLocal() as session, session.begin():
        import_programmes(session)


if __name__ == "__main__":
    main()
