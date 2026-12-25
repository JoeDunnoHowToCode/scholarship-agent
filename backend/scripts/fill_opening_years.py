"""把已存申請期漏掉的開放日補上：官網只寫月日時，用截止日推算年份（issue #170）。不呼叫 AI。

只補開放日與核對狀態；截止日、上下架狀態都不動（extract --cycles-only 會把已下架的重新放上列表，不能用）。
寫入後接著跑 `uv run python -m app.features.scholarships.cycles` 更新狀態。

用法：
  uv run python scripts/fill_opening_years.py                 只列出會補哪些（預設，不寫入）
  uv run python scripts/fill_opening_years.py --apply         先備份要改的列，再寫入
  uv run python scripts/fill_opening_years.py --restore 檔案   用備份檔還原
"""

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.scholarships import cycles
from app.features.scholarships.models import OPENS_YEAR_INFERRED, Cycle, Scholarship
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git


def opening_day(cycle: Cycle, windows: list[dict[str, Any]]) -> date | None:
    """這個申請期的開放日：找引用與截止月日都一樣的窗口，用截止日推算年份；找不到就回傳 None。"""
    zone = ZoneInfo(cycle.timezone) if cycle.timezone and not cycle.timezone_assumed else cycles.EARLIEST_ZONE
    closes = cycle.closes_at.astimezone(zone).date()
    for w in windows:
        same = w.get("evidence") == cycle.evidence and (w.get("closes_month"), w.get("closes_day")) == (closes.month, closes.day)
        if same and w.get("opens_month") and w.get("opens_day") and not w.get("opens_year"):
            return cycles.opens_before(w["opens_month"], w["opens_day"], closes)
    return None


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="補上已存申請期的開放日（官網只寫月日）")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只列出）")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    args = parser.parse_args(argv)

    if args.restore:
        saved: dict[str, str | None] = json.loads(args.restore.read_text(encoding="utf-8"))
        for key, verification in saved.items():
            cycle = session.get(Cycle, int(key))
            if cycle is not None:  # 之後重抽過的申請期是新的一列，不用還原
                cycle.opens_at, cycle.verification = None, verification
        session.flush()
        print(f"已還原 {len(saved)} 個申請期")
        return 0

    found: list[tuple[Cycle, date]] = []
    print("獎學金 id\t開放日\t截止")
    for cycle, extracted in session.execute(
        select(Cycle, Scholarship.extracted)
        .join(Scholarship, Scholarship.id == Cycle.scholarship_id)
        .where(Cycle.opens_at.is_(None), Cycle.estimated.is_(False))
        .order_by(Cycle.scholarship_id, Cycle.closes_at)
    ):
        if opens := opening_day(cycle, extracted.get("windows") or []):
            found.append((cycle, opens))
            print(f"{cycle.scholarship_id}\t{opens}\t{cycle.closes_at:%Y-%m-%d}")
    print(f"會補 {len(found)} 個申請期的開放日")
    if not args.apply:
        print("只列出；要寫入請加 --apply")
        return 0
    backup = args.backup or BACKUP_DIR / f"fill-opening-years-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    # 先備份舊值（開放日原本都是空的，只要記核對狀態），再寫入
    backup.write_text(json.dumps({cycle.id: cycle.verification for cycle, _ in found}), encoding="utf-8")
    for cycle, opens in found:
        cycle.opens_at = cycles.to_utc(
            opens.year, opens.month, opens.day, "00:00", None if cycle.timezone_assumed else cycle.timezone
        )[0]
        if cycle.verification == "supported":
            cycle.verification = OPENS_YEAR_INFERRED
    session.flush()
    print(f"已寫入 {len(found)} 個；備份在 {backup}")
    return 0


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
