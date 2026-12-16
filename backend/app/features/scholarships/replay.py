"""用過去真的重抽重跑新的判斷規則（docs/change-update-plan.md）：只讀資料庫與快照，不呼叫 AI、不寫入。

每一次重抽 = 某個來源在某一天（台灣時間）有 extract 的 AI 呼叫。拿那一天之前最後一版網頁（舊）
和那一天最後一版網頁（新）比對，算出新規則會不會擋下這次重抽。

用法：
    uv run python -m app.features.scholarships.replay --rule lines [--days 7] [--snapshot-dir 路徑]
"""

import argparse
from collections import Counter
from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.fetch.text import decode_snapshot, html_to_text, pdf_to_text
from app.core.storage.base import SnapshotStore
from app.core.storage.local import LocalSnapshotStore
from app.features.scholarships.textdiff import changed_lines
from app.features.sources.fetch import snapshot_store
from app.shared.db import SessionLocal

TAIPEI_DAY = "(called_at at time zone 'Asia/Taipei')::date"


def reextractions(session: Session, days: int) -> list[tuple[int, date]]:
    """最近 days 天（台灣日期）每一次重抽：（來源 id, 日期）。"""
    rows = session.execute(text(f"""
        select distinct source_id, {TAIPEI_DAY} from llm_calls
        where feature = 'extract' and source_id is not null
          and called_at >= now() - make_interval(days => :days)
        order by 2, 1"""), {"days": days})
    return [(int(source_id), day) for source_id, day in rows]


def page_text(session: Session, source_id: int, day: date, before: bool, store: SnapshotStore) -> str | None:
    """這個來源在那一天（before=True：那一天之前）每個網址最後一版的文字，照網址排序接起來；沒有快照就是 None。"""
    compare = "<" if before else "<="
    rows = session.execute(text(f"""
        select distinct on (url) file_path from snapshots
        where source_id = :source and (fetched_at at time zone 'Asia/Taipei')::date {compare} :day
        order by url, fetched_at desc"""), {"source": source_id, "day": day}).scalars().all()
    if not rows:
        return None
    texts = []
    for file_path in rows:
        data = store.read_bytes(file_path)
        texts.append(pdf_to_text(data) if file_path.endswith(".pdf") else html_to_text(decode_snapshot(data)))
    return "\n\n".join(texts)


def replay_lines(session: Session, days: int, store: SnapshotStore) -> Counter[str]:
    """段 1 的規則：文字沒有任何變動的字，就不重抽。回傳每種結果的次數。"""
    tally: Counter[str] = Counter()
    for source_id, day in reextractions(session, days):
        try:
            old = page_text(session, source_id, day, before=True, store=store)
            new = page_text(session, source_id, day, before=False, store=store)
        except OSError:
            tally["快照檔案讀不到"] += 1
            continue
        if old is None or new is None:
            tally["第一次抽（沒有舊版可比）"] += 1
        elif changed_lines(old, new):
            tally["文字有變：照舊重抽"] += 1
        else:
            tally["文字沒變：新規則會擋下"] += 1
    return tally


def main() -> None:
    parser = argparse.ArgumentParser(description="用過去的重抽重跑新的判斷規則（只讀、不呼叫 AI）")
    parser.add_argument("--rule", choices=["lines"], required=True, help="lines：段 1，文字沒變就不重抽")
    parser.add_argument("--days", type=int, default=7, help="看最近幾天的重抽（預設 7）")
    parser.add_argument("--snapshot-dir", type=Path, help="快照資料夾（預設依設定，見 snapshot_store）")
    args = parser.parse_args()
    store = LocalSnapshotStore(args.snapshot_dir) if args.snapshot_dir else snapshot_store()
    with SessionLocal() as session:
        tally = replay_lines(session, args.days, store)
    total = sum(tally.values())
    print(f"最近 {args.days} 天的重抽：{total} 次")
    for outcome, count in tally.most_common():
        print(f"  {outcome}：{count}")


if __name__ == "__main__":
    main()
