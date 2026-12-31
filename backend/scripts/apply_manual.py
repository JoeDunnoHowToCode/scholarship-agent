"""把人工查過官網的修正寫進資料庫（issue #162，docs/fix-303-plan.md）。不呼叫 AI；重抽後修正會保留。

用法：
  uv run python scripts/apply_manual.py 修正檔.json            只印改前改後（預設，不寫入）
  uv run python scripts/apply_manual.py 修正檔.json --apply    先備份要改的列，再寫入
  uv run python scripts/apply_manual.py 修正檔.json --refresh  官網改版後用（可以和 --apply 一起用），見下面
  uv run python scripts/apply_manual.py --restore 備份檔.json  用備份檔整批還原（包含 --refresh 新增的變更紀錄）

修正檔：[{"id": 108, "manual": {"欄位": {"value": ..., "evidence": ["官網逐字原文"], "at": "2026-12-23"}}}]
欄位名與 value 的型別見 app/features/scholarships/manual.py。同一筆可以分好幾批改，之前改過的欄位會留著。
只要有一句引用不在原文、或格式不對，就以結束碼 1 結束，整批都不寫。
不加 --refresh 時，引用和上次抽取的那一版網頁核對；官網沒有變，所以不寫變更紀錄、不送通知。

--refresh（issue #212）：讀完最新一版網頁後，把更新寫進去，並標記這一版已讀，之後不會再被當成有變動。
- 引用和最新一版網頁核對。讀過、沒有要改的，寫 {"id": 108, "manual": {}}，只標記已讀。
- 舊網頁有、新網頁找不到的引用，那個欄位一定要重新給值；同一個來源還在網站上的獎學金要放在同一個檔。
  少了任何一項就列出來，整批都不寫。
- 已封存的不強制放；但主要那一筆（key=main）已封存時也要自己放進來，不然這個來源還是會被當成沒讀過。
- 截止日、國籍、學位等重要欄位真的有變時會寫變更紀錄（規則和重抽一樣），之後可能送出通知。
"""

import argparse
import enum
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter
from sqlalchemy import Date, DateTime, Enum, delete, inspect, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.scholarships import manual
from app.features.scholarships.extract import (
    clean_country_codes,
    documents,
    record_changes,
    relevance_fingerprint,
    snapshot_text,
    vanished_quotes,
    write_children,
    write_columns,
)
from app.features.scholarships.models import (
    Change,
    Cycle,
    Requirement,
    Scholarship,
    ScholarshipCategory,
    ScholarshipStatus,
)
from app.features.scholarships.schemas import ScholarshipDraft
from app.features.sources.models import Source
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git
CHILDREN = (ScholarshipCategory, Requirement, Cycle)  # 還原時照這個順序：文件要指向類別


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Any
    evidence: list[str]
    at: date


class Fix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    manual: dict[str, Entry]


Plan = tuple[Scholarship, ScholarshipDraft, dict[str, Any]]


@dataclass(frozen=True)
class Page:
    """一個來源最新一版的網頁（--refresh 用）。"""

    hashes: list[str]  # 每一頁的內容雜湊，和 extract_source 存進 meta.snapshots 的一樣
    text: str
    relevance: str
    snapshot_id: int  # 最新的一份快照，變更紀錄會指向它


def newest_page(session: Session, source_id: int) -> Page | None:
    """來源最新一版的網頁；一份快照都沒有就是 None。"""
    snapshots = documents(session, session.get_one(Source, source_id))
    if not snapshots:
        return None
    hashes = sorted(s.content_hash for s in snapshots)
    return Page(
        hashes,
        snapshot_text(session, source_id, hashes),
        relevance_fingerprint(session, source_id, hashes),
        max(snapshots, key=lambda snapshot: snapshot.fetched_at).id,
    )


def left_out(session: Session, source_id: int, ids: set[int]) -> list[int]:
    """同一個來源還在網站上、但不在修正檔裡的獎學金。extract_source 只看主要那一筆決定要不要重讀，
    所以漏掉的不會再被讀到；頁面上已消失（gone）或已封存的不算。"""
    rows = session.scalars(
        select(Scholarship)
        .where(
            Scholarship.source_id == source_id,
            Scholarship.status != ScholarshipStatus.ARCHIVED,
            Scholarship.id.not_in(ids),
        )
        .order_by(Scholarship.id)
    )
    return [row.id for row in rows if not row.extracted.get("gone")]


def mark_read(extracted: dict[str, Any], page: Page) -> dict[str, Any]:
    """記下讀的是這一版網頁，之後 extract_source 就不會再當成有變動。"""
    return {**extracted, "meta": {**extracted["meta"], "snapshots": page.hashes}, "relevance": page.relevance}


def check(session: Session, row: Scholarship | None, entries: dict[str, Any], page: Page | None = None) -> list[str]:
    """這一筆修正的問題；沒有問題就是空清單。有給 page（--refresh）就用最新一版原文核對引用。"""
    if row is None or row.source_id is None:
        return ["找不到這筆獎學金，或它沒有來源"]
    problems = []
    text = page.text if page else snapshot_text(session, row.source_id, row.extracted["meta"]["snapshots"])
    for field, entry in entries.items():
        try:
            value = manual.parse(field, entry["value"])
        except ValueError as error:
            problems.append(f"{field}：格式不對：{error}")
            continue
        problems += [f"{field}：引用不在原文：{quote}" for quote in manual.missing_quotes(entry, text)]
        if field == "duplicate_of" and value is not None and (value == row.id or session.get(Scholarship, value) is None):
            problems.append(f"duplicate_of：不能指向 {value}")
    if page:
        old_text = snapshot_text(session, row.source_id, row.extracted["meta"]["snapshots"])
        problems += [
            f"{field}：引用在新網頁找不到了，要重新給值：{quote}"
            for field, quote in vanished_quotes(row.extracted, old_text, page.text) if field not in entries
        ]
    return problems


def current(row: Scholarship, field: str) -> Any:
    """改之前（或改之後）這個欄位的值，給報告用。"""
    if field == "nationality":
        return {key: row.extracted.get(key) for key in manual.NationalityValue.model_fields}
    if field in ("official_url", "duplicate_of"):
        return getattr(row, field)
    if field in ("award_type", "not_for_taiwan", "short_name", "funding_level"):
        return ((row.extracted.get("manual") or {}).get(field) or {}).get("value")
    return row.extracted.get(field)


def shown(value: Any) -> str:
    """報告上的值：清單裡每一項拿掉空的欄位，比較好讀。"""
    if isinstance(value, list):
        value = [{k: v for k, v in i.items() if v not in (None, [], "")} if isinstance(i, dict) else i for i in value]
    return json.dumps(value, ensure_ascii=False)


def dump(row: Any) -> dict[str, Any]:
    """一列資料的所有欄位，換成 JSON 存得下的樣子；向量不會改，不用備份。"""
    values = {c.key: getattr(row, c.key) for c in inspect(type(row)).column_attrs if c.key != "embedding"}
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()}


def load(model: Any, saved: dict[str, Any]) -> dict[str, Any]:
    """dump 的反向：日期與列舉換回原本的型別。"""
    def typed(key: str, value: Any) -> Any:
        kind = model.__table__.c[key].type
        if value is None or not isinstance(kind, (DateTime, Date, Enum)):
            return value
        python: Any = kind.python_type
        return python(value) if issubclass(python, enum.Enum) else python.fromisoformat(value)

    return {key: typed(key, value) for key, value in saved.items()}


def restore(session: Session, path: Path) -> int:
    saved = json.loads(path.read_text(encoding="utf-8"))
    for item in saved:
        values = load(Scholarship, item["scholarship"])
        row = session.get_one(Scholarship, values["id"])
        for key, value in values.items():
            setattr(row, key, value)
        for model in CHILDREN:
            session.execute(delete(model).where(model.scholarship_id == row.id))
            session.add_all(model(**load(model, child)) for child in item[model.__tablename__])
            session.flush()
        # 只刪那次 --refresh 新增的變更紀錄；較早的備份檔沒有這一項
        session.execute(delete(Change).where(Change.id.in_(item.get("new_changes", []))))
    print(f"已還原 {len(saved)} 筆")
    return 0


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="把人工修正寫進資料庫")
    parser.add_argument("file", type=Path, nargs="?", help="修正檔")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只印改前改後）")
    parser.add_argument("--refresh", action="store_true", help="官網改版後用：引用和最新一版網頁核對，並標記為已讀")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    args = parser.parse_args(argv)
    if args.restore:
        return restore(session, args.restore)
    if args.file is None:
        parser.error("要給修正檔，或用 --restore 指定備份檔")

    fixes = TypeAdapter(list[Fix]).validate_json(args.file.read_text(encoding="utf-8"))
    problems: list[str] = []
    plans: list[tuple[Plan, dict[str, Any]]] = []
    seen: set[int] = set()
    pages: dict[int, Page | None] = {}  # 來源 id → 最新一版網頁；同一個來源只讀一次
    for fix in fixes:
        entries = {field: entry.model_dump(mode="json") for field, entry in fix.manual.items()}
        # 寫入時鎖住那一列，避免和背景工作同時改同一筆
        row = session.get(Scholarship, fix.id, with_for_update=True if args.apply else None)
        page = None
        if args.refresh and row is not None and row.source_id is not None:
            if row.source_id not in pages:
                pages[row.source_id] = newest_page(session, row.source_id)
            page = pages[row.source_id]
            if page is None:
                problems.append(f"#{fix.id} 這個來源沒有下載過的網頁，不能用 --refresh")
                continue
        found = check(session, row, entries, page) + (["同一個 id 出現兩次"] if fix.id in seen else [])
        seen.add(fix.id)
        if row is not None and not found:
            if page and not entries:  # 讀過、沒有要改的：只標記已讀，欄位原封不動
                plans.append(((row, ScholarshipDraft.model_validate(row.extracted), mark_read(row.extracted, page)), entries))
                continue
            merged = {**(row.extracted.get("manual") or {}), **entries}
            draft, extracted = manual.overlay(ScholarshipDraft.model_validate(row.extracted), row.extracted, merged)
            found = [f"國碼不存在：{code}" for code in clean_country_codes(draft)[1]]
            if page:
                extracted = mark_read(extracted, page)
            plans.append(((row, draft, extracted), entries))
        problems += [f"#{fix.id} {problem}" for problem in found]
    for source_id in pages:
        if missing := left_out(session, source_id, seen):
            ids = "、".join(map(str, missing))
            problems.append(f"來源 {source_id}：同一個來源還有其他獎學金沒放進修正檔：{ids}")
    if problems:
        print("\n".join(problems))
        print(f"有 {len(problems)} 個問題，整批都不寫入")
        return 1

    changed = [(plan, entries) for plan, entries in plans if plan[0].extracted != plan[2]]
    before = [{field: current(plan[0], field) for field in entries} for plan, entries in changed]
    print(f"修正檔 {len(fixes)} 筆：要改 {len(changed)} 筆，已經是這樣的 {len(fixes) - len(changed)} 筆")
    for (plan, entries), old in zip(changed, before, strict=True):
        print(f"\n#{plan[0].id} {plan[0].name}{'' if entries else '：只標記已讀，欄位不變'}")
        for field, entry in entries.items():
            print(f"  {manual.LABELS.get(field, field)}\n    改前：{shown(old[field])}\n    改後：{shown(entry['value'])}")
    if not args.apply:
        print("\n只試跑；要寫入請加 --apply")
        return 0
    if not changed:
        return 0

    backup = args.backup or BACKUP_DIR / f"apply-manual-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    if backup.exists():
        print(f"備份檔已經存在，不覆蓋：{backup}")
        return 1
    backup.parent.mkdir(parents=True, exist_ok=True)
    saved = []
    for (row, _, _), _ in changed:
        children = {m.__tablename__: session.scalars(select(m).where(m.scholarship_id == row.id)).all() for m in CHILDREN}
        saved.append({"scholarship": dump(row), **{name: [dump(c) for c in rows] for name, rows in children.items()}})
    for item, ((row, draft, extracted), entries) in zip(saved, changed, strict=True):
        if not entries:
            row.extracted = extracted  # JSONB 整個重新指定
            continue
        old = row.extracted
        write_columns(row, draft, extracted)
        if row.source_id is not None and (page := pages.get(row.source_id)):
            records = record_changes(session, row, old, extracted, page.snapshot_id)
            session.flush()  # 先拿到 id，還原時才知道要刪哪幾筆
            item["new_changes"] = [record.id for record in records]
        write_children(session, row, draft, extracted)
        if "duplicate_of" in entries:
            row.duplicate_of = entries["duplicate_of"]["value"]  # 之後每天的去重也照用（dedup.follow_manual）
    session.flush()
    # 交易還沒提交：備份檔寫不出來就整批不寫入
    backup.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    print(f"\n已寫入 {len(changed)} 筆；備份在 {backup}")
    print("接著執行 uv run python -m app.features.scholarships.cycles 更新封存狀態與預估申請期")
    return 0


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
