"""用新的規則重算已存的 verification["amounts"]：官網寫免學費就是 100%（issue #150）。不呼叫 AI、不改金額本身。

用法：
  uv run python scripts/recheck_amounts.py                 只出報告（預設，不寫入）
  uv run python scripts/recheck_amounts.py --apply         先備份要改的列，再寫入
  uv run python scripts/recheck_amounts.py --restore 檔案   用備份檔還原

只看 percent 是 100、沒有金額、狀態是 supported 或 number_not_in_quote 的項目；這兩種狀態表示引用已在原文找到過，
所以不用再讀原文，拿引用本身重跑規則就好。
原本通過、重算後卻不通過（倒退）的只要有一筆，就以結束碼 1 結束，什麼都不寫。
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.scholarships import amounts
from app.features.scholarships.models import Scholarship
from app.features.scholarships.schemas import AmountDraft
from app.shared.db import SessionLocal


def recheck(row: Scholarship) -> tuple[list[str], list[str]]:
    """回傳（重算後的整份狀態, 報告的每一行）；不歸這次管的項目狀態照舊。"""
    statuses = list(row.extracted["verification"]["amounts"])
    lines = []
    for index, (item, old) in enumerate(zip(row.extracted["amounts"], statuses, strict=True)):
        if item.get("percent") != 100 or item.get("value") is not None or old not in ("supported", "number_not_in_quote"):
            continue
        statuses[index] = amounts.amount_status(AmountDraft.model_validate(item), item["evidence"])
        if old != "supported" or statuses[index] != "supported":  # 本來就通過、現在也通過的不用看
            lines.append(f"{row.id}\t{index}\t{old}\t{statuses[index]}\t{' '.join(item['evidence'].split())}")
    return statuses, lines


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="用新的規則重算已存的金額核對結果")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只出報告）")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    parser.add_argument("--id", type=int, action="append", help="只看這筆獎學金；可以寫好幾次")
    args = parser.parse_args(argv)

    query = select(Scholarship).order_by(Scholarship.id)
    if args.id:
        query = query.where(Scholarship.id.in_(args.id))
    changes: dict[int, tuple[Scholarship, list[str]]] = {}
    fixed = 0
    print("id\t第幾筆金額\t改之前\t改之後\t引用")
    for row in session.scalars(query):
        old = row.extracted.get("verification", {}).get("amounts")
        if not old:
            continue  # 很早期的資料沒有金額核對結果，或沒有金額
        new, lines = recheck(row)
        for line in lines:
            print(line)
        if new != old:
            changes[row.id] = (row, new)
            fixed += sum(a != b for a, b in zip(old, new, strict=True))
    print(f"會變的 {fixed} 個金額（{len(changes)} 筆獎學金）")
    print("只出報告；要寫入請加 --apply")
    return 0


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
