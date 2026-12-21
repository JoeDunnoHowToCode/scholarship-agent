"""用新的學位規則重算已存的 verification["degrees"]（issue #120）。不呼叫 AI、不改學位與證據句。

用法：
  uv run python scripts/recheck_degrees.py                 只出報告（預設，不寫入）
  uv run python scripts/recheck_degrees.py --apply         先備份要改的列，再寫入
  uv run python scripts/recheck_degrees.py --restore 檔案   用備份檔還原

規則通過就記成 supported；這裡只重跑程式規則那一關，不重跑引用與 AI 關卡（計畫禁止呼叫 AI）。
原本通過、新規則卻不通過的列（倒退）只要有一筆，就以結束碼 1 結束，什麼都不寫。
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.scholarships import rules
from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git


def report_line(row: Scholarship, old: str, new: str) -> str:
    kind = rules.degree_evidence_kind(list(row.degrees), [row.extracted.get("degrees_evidence")])
    evidence = " ".join((row.extracted.get("degrees_evidence") or "").split())
    return f"{row.id}\t{old}\t{new}\t{kind}\t{evidence}"


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="用新的學位規則重算已存的學位檢查結果")
    parser.add_argument("--dry-run", action="store_true", help="只出報告（預設就是這樣）")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只出報告）")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    parser.add_argument("--id", type=int, action="append", help="只看這筆獎學金；可以寫好幾次")
    args = parser.parse_args(argv)

    if args.restore:
        saved: dict[str, str] = json.loads(args.restore.read_text(encoding="utf-8"))
        for key, status in saved.items():
            row = session.get(Scholarship, int(key))
            if row is not None:
                set_status(row, status)
        session.flush()
        print(f"已還原 {len(saved)} 筆")
        return 0

    query = select(Scholarship).order_by(Scholarship.id)
    if args.id:
        query = query.where(Scholarship.id.in_(args.id))
    changes: dict[int, tuple[Scholarship, str]] = {}
    regressions = []
    print("id\t改之前\t改之後\t證據句支持\t證據句")
    for row in session.scalars(query):
        old = row.extracted.get("verification", {}).get("degrees")
        if old not in ("supported", "degree_not_in_quote"):
            continue  # 沒值、沒引用、引用不在原文、AI 判斷的：不是學位規則決定的，不重算
        passes = all(rules.degree_supported(d, [row.extracted.get("degrees_evidence")]) for d in row.degrees)
        if old == "supported" and not passes:
            regressions.append(row)
            print(report_line(row, old, "degree_not_in_quote"))
        elif old == "degree_not_in_quote" and passes:
            changes[row.id] = (row, old)
            print(report_line(row, old, "supported"))
        elif old == "degree_not_in_quote":
            print(report_line(row, old, old))  # 沒變，列出來看是部分支持還是完全沒提學位
    print(f"變成 supported {len(changes)} 筆；倒退 {len(regressions)} 筆")
    if regressions:
        print("有原本通過、改後不通過的列，不寫入")
        return 1
    if not args.apply:
        print("只出報告（--dry-run）；要寫入請加 --apply")
        return 0
    backup = args.backup or BACKUP_DIR / f"recheck-degrees-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    # 先備份舊值，再寫入
    backup.write_text(json.dumps({str(i): old for i, (_, old) in changes.items()}, ensure_ascii=False), encoding="utf-8")
    for row, _ in changes.values():
        set_status(row, "supported")
    session.flush()
    print(f"已寫入 {len(changes)} 筆；備份在 {backup}")
    return 0


def set_status(row: Scholarship, status: str) -> None:
    # 不寫變更紀錄（Change）：變更紀錄只記 changes.IMPORTANT_FIELDS 的欄位（學位清單、國籍、申請期等），
    # 核對結果 verification 不在裡面；這裡也不改學位清單本身，和 extract.recheck_rules 的做法一樣
    verification = {**row.extracted.get("verification", {}), "degrees": status}
    row.extracted = {**row.extracted, "verification": verification}  # JSONB 整個重新指定


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
