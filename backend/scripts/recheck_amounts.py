"""用新的規則重算已存的 verification["amounts"]：官網寫免學費就是 100%（issue #150）。不呼叫 AI、不改金額本身；
狀態有變的，extracted["amount"] 與 scholarships.amount 這兩欄文字（沒通過的會寫「待確認」）也重新產生。

用法：
  uv run python scripts/recheck_amounts.py                 只出報告（預設，不寫入）
  uv run python scripts/recheck_amounts.py --apply         先備份要改的列，再寫入
  uv run python scripts/recheck_amounts.py --restore 檔案   用備份檔還原

只看 percent 是 100、沒有金額、狀態是 supported 或 number_not_in_quote 的項目；這兩種狀態表示引用已在原文找到過，
所以不用再讀原文，拿引用本身重跑規則就好。
原本通過、重算後卻不通過（倒退）的只要有一筆，就以結束碼 1 結束，什麼都不寫。
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.scholarships import amounts
from app.features.scholarships.models import Scholarship
from app.features.scholarships.schemas import AmountDraft
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git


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

    if args.restore:
        saved: dict[str, dict[str, Any]] = json.loads(args.restore.read_text(encoding="utf-8"))
        for key, old_values in saved.items():
            row = session.get(Scholarship, int(key))
            if row is not None:
                set_values(row, **old_values)
        session.flush()
        print(f"已還原 {len(saved)} 筆")
        return 0

    query = select(Scholarship).order_by(Scholarship.id)
    if args.id:
        query = query.where(Scholarship.id.in_(args.id))
    changes: dict[int, tuple[Scholarship, list[str]]] = {}
    fixed = regressions = 0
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
            regressions += sum(a == "supported" != b for a, b in zip(old, new, strict=True))
            fixed += sum(a != b for a, b in zip(old, new, strict=True))
    print(f"會變的 {fixed} 個金額（{len(changes)} 筆獎學金）；倒退 {regressions} 個")
    if regressions:
        print("有原本通過、改後不通過的金額，不寫入")
        return 1
    if not args.apply:
        print("只出報告；要寫入請加 --apply")
        return 0
    backup = args.backup or BACKUP_DIR / f"recheck-amounts-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    # 先備份舊值，再寫入
    backup_values = {
        i: {"statuses": row.extracted["verification"]["amounts"], "extracted_amount": row.extracted.get("amount"),
            "amount": row.amount}
        for i, (row, _) in changes.items()
    }
    backup.write_text(json.dumps(backup_values, ensure_ascii=False), encoding="utf-8")
    for row, new in changes.values():
        items = [{**item, "status": status} for item, status in zip(row.extracted["amounts"], new, strict=True)]
        text = amounts.describe(items)
        set_values(row, new, text, text)
    session.flush()
    print(f"已寫入 {len(changes)} 筆；備份在 {backup}")
    return 0


def set_values(row: Scholarship, statuses: list[str], extracted_amount: str | None, amount: str | None) -> None:
    # 不寫變更紀錄（Change）：核對結果不是官網內容的變更
    verification = {**row.extracted["verification"], "amounts": statuses}
    row.extracted = {**row.extracted, "verification": verification, "amount": extracted_amount}  # JSONB 整個重新指定
    row.amount = amount


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
