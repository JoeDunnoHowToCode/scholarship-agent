"""找出重複的獎學金（ADR-048）：只用規則比對網址、提供者和名稱，不花 AI 費用。

用法：uv run python -m app.features.scholarships.dedup
"""

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships.models import MAIN_KEY, Scholarship, ScholarshipStatus
from app.features.scholarships.scope import school_domain
from app.features.search.similar import similar_pairs
from app.features.sources.models import Source
from app.shared.db import SessionLocal


def normalize_url(url: str) -> str:
    """把寫法不同、其實同一頁的網址變成同一個字串。

    例如 "HTTP://www.Example.eu/Apply/#deadlines" → "https://example.eu/Apply"。
    路徑的大小寫和查詢字串（? 後面）保留，因為它們可能指向不同的頁面。
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme == "http":
        scheme = "https"  # 同一個網站通常 http 會轉到 https
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")  # 結尾的 / 有沒有都是同一頁
    return urlunsplit((scheme, host, path, parts.query, ""))  # 最後的空字串：丟掉 # 錨點


def normalize_name(text: str) -> str:
    """名稱只留文字和數字，方便比對。

    全形轉半形（NFKC）、不分大小寫（casefold），再去掉空白、標點和符號（例如「–」）。
    中文字也算文字，會保留。
    """
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(char for char in text if char.isalnum())


@dataclass(frozen=True)
class Candidate:
    """要比對的一筆獎學金：只放比對需要的欄位。"""

    id: int
    provider: str | None
    name: str
    official_url: str | None
    main: bool = True  # 是不是頁面的主角（ADR-108）；同一頁的其他獎學金網址和主角一樣，不拿網址比對
    active: bool = True  # 使用中（不是封存）；同一組裡優先當代表（總檢查 A4）
    tie: str | None = None  # 綁在哪（scope.py）；不同類型不合併
    source_id: int | None = None  # 抽自哪個來源；綁學程的分身只跟同來源的主角比
    amount: str | None = None  # 金額原文
    deadline: str | None = None  # 截止日（抽取結果的 deadline）
    group: str = ""  # 綁學校的學校網域組（scope.school_domain）；綁學校只在同一組內比
    off_site: bool = False  # 線索卡：在別人網頁看到的；不當代表，跟人走的會指向官網卡


def amount_items(amount: str | None) -> frozenset[str]:
    """金額拆成項目、去掉括號裡的條件，比較時不管順序。

    例如「每月 1,400 EUR（生活津貼）；總額 18,000 EUR（學費補助）」→ {"每月 1,400 EUR", "總額 18,000 EUR"}。
    """
    if not amount:
        return frozenset()
    return frozenset(re.sub(r"（[^（）]*）", "", part).strip() for part in amount.split("；"))


GENERIC_WORDS = re.compile(r"scholarships?|programme|program")


def core_name(name: str) -> str:
    """名稱去掉 scholarship(s)／programme 這類通用字後的核心字：「Eiffel Scholarships」→ "eiffel"。"""
    return GENERIC_WORDS.sub("", normalize_name(name))


def same_portable(lead: Candidate, official: Candidate) -> bool:
    """跟人走的線索卡名稱核心字，包含在官網卡的核心字裡（只比單向，避免短名字包含一堆）。"""
    core = core_name(lead.name)
    return bool(core) and core in core_name(official.name)


def programme_twin(card: Candidate, main: Candidate) -> bool:
    """學程網站上的非主角卡，其實就是主角的同一個獎學金（分身）。

    名稱相同、金額項目相同，或兩張都沒金額但截止日相同（#6141/#49）。
    """
    if normalize_name(card.name) == normalize_name(main.name):
        return True
    if card.amount or main.amount:
        return amount_items(card.amount) == amount_items(main.amount)
    return card.deadline is not None and card.deadline == main.deadline


def find_duplicates(items: list[Candidate]) -> dict[int, int]:
    """回傳 {重複的 id: 代表的 id}；沒有重複的不會出現。

    兩筆算重複：官方網址相同，或「提供者＋名稱」都相同。
    只比名稱不夠：很多不同學程都叫 "Erasmus Mundus Scholarships"。
    重複會傳遞（A 像 B、B 像 C，三筆就是同一組），每組由使用中的優先、再由最小的 id 代表。
    """
    # 併查集（union-find）：每筆記住自己的「上一層」，一路往上找到的就是組長
    parent = {item.id: item.id for item in items}
    active = {item.id: item.active for item in items}

    off_site = {item.id: item.off_site for item in items}

    def rank(item_id: int) -> tuple[bool, bool, int]:
        # 排越前面越適合當組長：使用中的（not True = False）排在封存的前面，再來不是線索卡的優先，最後比 id
        return not active[item_id], off_site[item_id], item_id

    def leader(item_id: int) -> int:
        while parent[item_id] != item_id:
            item_id = parent[item_id]
        return item_id

    def join(a: int, b: int) -> None:
        # 合併兩組：排在後面的組長改掛到排在前面的組長底下（使用中的優先，再比 id）
        winner, loser = sorted((leader(a), leader(b)), key=rank)
        if winner != loser:
            parent[loser] = winner

    first_with_key: dict[tuple[str, ...], int] = {}  # 比對鍵 → 第一個有這個鍵的 id
    for item in items:
        # 比對鍵前面加上類型與學校網域組：不同類型不合併，綁學校只跟同一所學校比
        scope = (item.tie or "", item.group if item.tie == "school" else "")
        keys: list[tuple[str, ...]] = []
        if item.official_url and item.main:
            keys.append((*scope, "url", normalize_url(item.official_url)))
        if item.provider:
            keys.append((*scope, "provider+name", normalize_name(item.provider), normalize_name(item.name)))
        for key in keys:
            if key not in first_with_key:
                first_with_key[key] = item.id
                continue
            join(first_with_key[key], item.id)
    # 綁學程：使用中的非主角卡跟同來源的主角比（封存的不比，避免金額剛好相同的舊卡被誤判）
    mains: dict[int | None, Candidate] = {i.source_id: i for i in items if i.tie == "programme" and i.main and i.source_id}
    for item in items:
        main = mains.get(item.source_id)
        if item.tie == "programme" and not item.main and item.active and main and programme_twin(item, main):
            join(item.id, main.id)
    # 跟人走：使用中的線索卡指向使用中的官網卡（封存的官網卡多是舊屆或別的計畫，不比）
    officials = [item for item in items if item.tie == "portable" and not item.off_site and item.active]
    for item in items:
        if item.tie == "portable" and item.off_site and item.active:
            for official in officials:
                if same_portable(item, official):
                    join(item.id, official.id)
    return {item.id: leader(item.id) for item in items if leader(item.id) != item.id}


def follow_manual(found: dict[int, int], marks: dict[int, int | None]) -> dict[int, int]:
    """人工指定的重複標記優先於規則（issue #162）：marks 是 {id: 代表的 id，或 None 代表不是重複}。

    代表自己也是重複時，一路指到最後的代表；規則和人工互相指時，以人工指的那筆當代表。
    """
    merged: dict[int, int] = {i: target for i, target in found.items() if i not in marks}

    def leader(item_id: int) -> int:
        while item_id in merged:
            item_id = merged[item_id]
        return item_id

    for item_id, target in marks.items():
        if target is None:
            continue
        if leader(target) == item_id:
            merged.pop(target)  # 規則把 target 併到這筆，人工說反過來
        if target != item_id:
            merged[item_id] = target
    return {item_id: leader(item_id) for item_id in merged}


SIMILAR_THRESHOLD = 0.95  # 向量相似度門檻（第 5 天，實測後再調）


def mark(session: Session) -> dict[int, int]:
    """依規則標記重複（ADR-048）：重複的那筆的 duplicate_of 指向代表的那筆。回傳 {重複: 代表}；呼叫的人負責 commit。"""
    rows = session.execute(
        select(Scholarship, Source.url).join(Source, Scholarship.source_id == Source.id)
    ).tuples().all()
    found = find_duplicates(
        [
            Candidate(
                r.id, r.provider, r.name, r.official_url, r.key == MAIN_KEY, r.status == ScholarshipStatus.ACTIVE,
                tie=r.tie, source_id=r.source_id, amount=r.amount, deadline=(r.extracted or {}).get("deadline"),
                group=school_domain(url), off_site=r.off_site,
            )
            for r, url in rows
        ]
    )
    ids = {row.id for row, _ in rows}
    marks = {row.id: entry["value"] for row, _ in rows if (entry := (row.extracted.get("manual") or {}).get("duplicate_of"))}
    found = follow_manual(found, {i: target for i, target in marks.items() if target is None or target in ids})
    for row, _ in rows:
        row.duplicate_of = found.get(row.id)
    return found


def main() -> None:
    """標記重複，印出這次 duplicate_of 有變動的 id（原值 → 新值，供還原），再列出向量相似的可能重複。"""
    with SessionLocal() as session, session.begin():
        before = dict(session.execute(select(Scholarship.id, Scholarship.duplicate_of)).tuples().all())
        found = mark(session)
        rows = session.scalars(select(Scholarship).where(Scholarship.source_id.is_not(None))).all()
        changed = {r.id: (before[r.id], found.get(r.id)) for r in rows if before[r.id] != found.get(r.id)}
        # 第 5 天：向量相似度的「可能重複」只列出、不自動標記（docs/day-05.md「Claude 自行決定」第 16 點）
        vectors = {r.id: list(r.embedding) for r in rows if r.embedding is not None and r.id not in found}
        names = {r.id: r.name for r in rows}
        pairs = similar_pairs(vectors, SIMILAR_THRESHOLD)
    print(f"{len(rows)} 筆獎學金，其中 {len(found)} 筆是重複：{found or '無'}")
    print(f"這次變動 {len(changed)} 筆（id：原本 → 現在）：")
    for i, (old, new) in sorted(changed.items()):
        print(f"  {i}: {old} → {new}")
    print(f"向量相似度 ≥ {SIMILAR_THRESHOLD} 的可能重複：{len(pairs)} 對")
    for a, b, similarity in pairs[:20]:
        print(f"  {similarity:.3f}  {a} {names[a][:40]}  ↔  {b} {names[b][:40]}")


if __name__ == "__main__":
    main()
