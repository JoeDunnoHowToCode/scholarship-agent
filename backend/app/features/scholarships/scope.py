"""判斷獎學金「綁在哪」（issue #108，docs/scholarship-scope-plan.md）：只用規則，不花 AI。

用法：
  uv run python -m app.features.scholarships.scope report          # 回填並印出統計與不確定清單
  uv run python -m app.features.scholarships.scope set <id> <tie>  # 手動決定，規則不覆寫
"""

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships.models import (
    MAIN_KEY,
    Scholarship,
    ScholarshipStatus,
    main_of,
)
from app.features.sources.models import Discovery, Source, SourceKind
from app.shared.db import SessionLocal

# 外部出資單位的關鍵字：政府、基金會、地區、公司，加上常被學校網頁介紹的知名計畫（2026-12-19 實際資料）。
# \b 是「單字邊界」：trust 不會對到 trustee 這種長字的一部分
EXTERNAL = re.compile(
    r"\b(ministry|minist[eè]re|ministerio|government|region of|r[ée]gion|foundation|fondation|fundaci[oó]n"
    r"|funda[cç][aã]o|fondazione|stiftung|trust|office|council|churches|ltd|limited|instituto|swedish institute"
    r"|infn|daad|ufa|franco-german|fulbright|chevening|commonwealth|colfuturo|aziz)\b|\.com\b",
    re.IGNORECASE,
)

# 學校的關鍵字（多國語言的「大學」「學院」等）
SCHOOL = re.compile(
    r"universit|college|school|hochschule|polytechn|politecnico|academy|akademi|conservatoire|institutet|[ée]cole",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Card:
    """判斷需要的欄位：卡片本身＋它的來源。"""

    name: str
    provider: str | None
    main: bool  # 是不是頁面的主角（key=main）
    programme_site: bool  # 來源是 Erasmus Mundus 學程網站（從 EACEA 目錄來的）
    official_kind: bool  # 來源的 kind 是政府或機構（不是大學網站）
    main_provider: str | None  # 同一個來源主角的提供者


def external(text: str | None) -> bool:
    """文字裡有外部出資單位的關鍵字。"""
    return bool(text and EXTERNAL.search(text))


def letters(text: str | None) -> str:
    """只留文字和數字、不分大小寫，比對「是不是同一個單位」用。"""
    return "".join(char for char in (text or "").casefold() if char.isalnum())


def other_school(provider: str | None, main_provider: str | None) -> bool:
    """提供者是一所學校，而且不是主角那邊的單位（兩邊互不包含）。"""
    if not provider or not SCHOOL.search(provider) or "consortium" in provider.casefold():
        return False
    own, main = letters(provider), letters(main_provider)
    return not main or (own not in main and main not in own)


# 兩段的國家尾碼（ac.uk、edu.pl、ac.za…）的第一段；不加 tldextract 套件（計畫「Agent 自行決定」第 9 點）
SECOND_LEVEL = {"ac", "co", "edu", "org", "gov", "com", "net"}


def school_domain(url: str) -> str:
    """用網址的網域把同一所學校分成一組：education.ki.se → ki.se；www.bath.ac.uk → bath.ac.uk。"""
    labels = (urlsplit(url).hostname or "").split(".")
    # 最後一段是兩個字母的國碼、前一段是 ac 這類時，網域要保留三段
    keep = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in SECOND_LEVEL else 2
    return ".".join(labels[-keep:])


def judge(card: Card) -> tuple[str, bool]:
    """回傳（tie, off_site）。依計畫的順序判斷，第一條成立就停。"""
    if card.programme_site:
        if card.main or "erasmus" in card.name.casefold():
            return "programme", False  # 規則 1、2
        if external(card.provider):
            return "portable", True  # 規則 3：學程網站只是線索頁
        if other_school(card.provider, card.main_provider):
            return "school", True  # 規則 4：真正官網是那所學校
        return "programme", False  # 規則 5
    if card.official_kind:
        # 規則 6：政府或機構自己的網站就是官網；提供者裡也有大學（合辦）是矛盾，交給使用者
        return ("unclear", False) if SCHOOL.search(card.provider or "") else ("portable", False)
    if external(card.provider):
        return "portable", True  # 規則 7：學校網頁只是線索頁
    if external(card.name):
        return "unclear", False  # 規則 8：名稱是外部單位、提供者卻是學校，交給使用者
    return "school", False  # 規則 9


OFFICIAL_KINDS = {SourceKind.GOVERNMENT, SourceKind.INSTITUTION}


def card_of(row: Scholarship, source: Source, main_provider: str | None) -> Card:
    """資料庫的一筆獎學金＋來源 → 判斷用的 Card。"""
    return Card(
        name=row.name,
        provider=row.provider,
        main=row.key == MAIN_KEY,
        programme_site=source.discovery == Discovery.CATALOGUE,  # 學程網站都是從 EACEA 目錄來的
        official_kind=source.kind in OFFICIAL_KINDS,
        main_provider=main_provider,
    )


def fill(session: Session) -> int:
    """規則只填 tie 還是空白的卡（使用者用 set 決定過的不覆寫），回傳填了幾張。呼叫的人負責 commit。"""
    rows = session.execute(
        select(Scholarship, Source).join(Source, Scholarship.source_id == Source.id).where(Scholarship.tie.is_(None))
    ).all()
    # 每個來源主角的提供者，一次查完（避免每張卡各查一次）
    mains = dict(session.execute(select(Scholarship.source_id, Scholarship.provider).where(Scholarship.key == MAIN_KEY)).tuples().all())
    for row, source in rows:
        row.tie, row.off_site = judge(card_of(row, source, mains.get(source.id)))
    return len(rows)


def fill_one(session: Session, row: Scholarship, source: Source) -> None:
    """抽取存檔後判斷這張卡；已經有 tie（規則判過或使用者決定過）的不動。"""
    if row.tie is not None:
        return
    main = session.scalars(main_of(source.id)).first()
    row.tie, row.off_site = judge(card_of(row, source, main.provider if main else None))


TIES = ("portable", "school", "programme", "unclear")


def set_tie(session: Session, scholarship_id: int, tie: str) -> None:
    """寫入使用者手動決定的 tie；之後 fill 不會覆寫。呼叫的人負責 commit。

    off_site：只有「跟人走」而且來源不是政府或機構官網時，才是在線索頁看到的卡；
    其他選擇（例如合辦選綁學校）都以這個來源為真正官網（決定 5）。
    """
    if tie not in TIES:
        raise ValueError(f"tie 只能是 {'／'.join(TIES)}，收到 {tie}")
    row = session.get_one(Scholarship, scholarship_id)
    source = session.get_one(Source, row.source_id)
    row.tie = tie
    row.off_site = tie == "portable" and source.kind not in OFFICIAL_KINDS


# 報告用的分類名稱：（tie, off_site）→ 白話
LABELS = {
    ("programme", False): "綁學程",
    ("school", False): "綁學校",
    ("portable", False): "跟人走（官網卡）",
    ("portable", True): "跟人走（線索卡）",
    ("school", True): "綁學校（學程網站上的他校獎學金，線索卡）",
    ("unclear", False): "不確定",
}


def report(session: Session) -> list[str]:
    """先用規則回填還沒判斷的卡，再列出網頁看得到的卡（不是重複、沒封存、有來源）的分類統計與「不確定」清單。

    清單只印 id、名稱、提供者，不印評分理由或個人資料。呼叫的人負責 commit。
    """
    filled = fill(session)
    rows = session.execute(
        select(Scholarship, Source.url)
        .join(Source, Scholarship.source_id == Source.id)
        .where(Scholarship.duplicate_of.is_(None), Scholarship.status != ScholarshipStatus.ARCHIVED)
        .order_by(Scholarship.id)
    ).tuples().all()
    counts = Counter((row.tie, row.off_site) for row, _ in rows)
    lines = [f"規則這次判斷了 {filled} 張還沒有 tie 的卡", f"看得到的卡：{len(rows)} 張"]
    lines += [f"{label}：{counts.pop(key, 0)}" for key, label in LABELS.items()]
    lines += [f"其他 tie={tie} off_site={off_site}：{n}" for (tie, off_site), n in counts.items()]  # 例如還沒判斷的
    schools = {school_domain(url) for row, url in rows if row.tie == "school" and not row.off_site}
    lines.append(f"綁學校的卡來自 {len(schools)} 個學校網域")
    lines.append("不確定清單（用 set <id> portable|school|programme 決定）：")
    lines += [f"  #{row.id} {row.name}｜{row.provider or '（沒寫提供者）'}" for row, _ in rows if row.tie == "unclear"]
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description="獎學金「綁在哪」（issue #108）")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("report", help="規則回填還沒判斷的卡，印出分類統計與不確定清單")
    manual = commands.add_parser("set", help="手動決定一張卡的 tie（規則之後不覆寫）")
    manual.add_argument("id", type=int)
    manual.add_argument("tie", choices=TIES)
    args = parser.parse_args()
    with SessionLocal() as session, session.begin():
        if args.command == "set":
            set_tie(session, args.id, args.tie)
            print(f"#{args.id} tie={args.tie}")
            return
        print("\n".join(report(session)))


if __name__ == "__main__":
    main()
