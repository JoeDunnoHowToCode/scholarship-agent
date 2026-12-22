"""用新的學位規則重算已存的 verification["degrees"]（issue #120）與
verification["categories"] 裡每一類的 degree_not_in_quote（issue #132）。不呼叫 AI、不改學位與證據句。

用法：
  uv run python scripts/recheck_degrees.py                 只出報告（預設，不寫入）
  uv run python scripts/recheck_degrees.py --apply         先備份要改的列，再寫入
  uv run python scripts/recheck_degrees.py --restore 檔案   用備份檔還原

規則通過就記成 supported；這裡只重跑程式規則那一關，不重跑引用與 AI 關卡（計畫禁止呼叫 AI）。
原本通過、新規則卻不通過的列，或某一類多出新的學位警告（倒退），只要有一筆，就以結束碼 1 結束，什麼都不寫。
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

from app.features.scholarships import rules, verify
from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git


def report_line(row: Scholarship, old: str, new: str) -> str:
    kind = rules.degree_evidence_kind(list(row.degrees), [row.extracted.get("degrees_evidence")])
    evidence = " ".join((row.extracted.get("degrees_evidence") or "").split())
    return f"{row.id}\t{old}\t{new}\t{kind}\t{evidence}"


DEGREE_ISSUE = "degree_not_in_quote:"


def recheck_categories(extracted: dict[str, Any]) -> dict[str, list[str]]:
    """重算每一類的學位警告；其他警告（名稱、名額）要原文才能算，照舊保留。沒有問題的類別不列。"""
    categories = extracted.get("categories", [])
    degree_issues: dict[str, list[str]] = {}
    for c in categories:
        # 同名的類別合併：verification 以名稱當鍵，分不出是哪一個，寧可多報也不漏掉
        degree_issues.setdefault(c["name"], []).extend(verify.category_degree_issues(
            c.get("degrees", []), c.get("degrees_evidence"), extracted.get("degrees_evidence"),
            multiple=len(categories) > 1))
    found = dict(extracted["verification"].get("categories", {}))
    for name, new in degree_issues.items():
        kept = [i for i in found.pop(name, []) if not i.startswith(DEGREE_ISSUE)]
        if issues := kept + list(dict.fromkeys(new)):
            found[name] = issues
    return found


def category_lines(row: Scholarship, old: dict[str, list[str]], new: dict[str, list[str]]) -> list[str]:
    """有變的類別各一行：id、類別名稱、改之前、改之後、證據句。"""
    evidence = {c["name"]: " ".join((c.get("degrees_evidence") or "").split())
                for c in row.extracted.get("categories", [])}
    if len(evidence) == 1:  # 只有一個類別時也會看整個獎學金的證據句（ADR-046），一起印出來才能核對
        whole = " ".join((row.extracted.get("degrees_evidence") or "").split())
        evidence = {name: text if whole == text else f"{text}（整個獎學金的）{whole}" for name, text in evidence.items()}
    return [
        f"{row.id}\t{name}\t{','.join(old.get(name, [])) or '-'}\t{','.join(new.get(name, [])) or '-'}\t{evidence[name]}"
        for name in evidence if old.get(name, []) != new.get(name, [])
    ]


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="用新的學位規則重算已存的學位檢查結果")
    parser.add_argument("--dry-run", action="store_true", help="只出報告（預設就是這樣）")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只出報告）")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    parser.add_argument("--id", type=int, action="append", help="只看這筆獎學金；可以寫好幾次")
    args = parser.parse_args(argv)

    if args.restore:
        saved: dict[str, str | dict[str, Any]] = json.loads(args.restore.read_text(encoding="utf-8"))
        for key, old_values in saved.items():
            row = session.get(Scholarship, int(key))
            if row is not None:
                # issue #120 那次的備份只存學位狀態的字串
                set_verification(row, {"degrees": old_values} if isinstance(old_values, str) else old_values)
        session.flush()
        print(f"已還原 {len(saved)} 筆")
        return 0

    query = select(Scholarship).order_by(Scholarship.id)
    if args.id:
        query = query.where(Scholarship.id.in_(args.id))
    changes: dict[int, tuple[Scholarship, str]] = {}
    regressions = []
    category_changes: dict[int, tuple[Scholarship, dict[str, list[str]]]] = {}
    category_regressions = 0
    lines: list[str] = []
    print("id\t改之前\t改之後\t證據句支持\t證據句")
    for row in session.scalars(query):
        verification = row.extracted.get("verification")
        if not verification:
            continue  # 很早期的資料沒有核對結果
        old_categories, new_categories = verification.get("categories", {}), recheck_categories(row.extracted)
        if old_categories != new_categories:
            category_changes[row.id] = (row, new_categories)
            lines += category_lines(row, old_categories, new_categories)
            category_regressions += sum(
                any(i not in old_categories.get(name, []) for i in issues) for name, issues in new_categories.items())
        old = verification.get("degrees")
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
    print("\nid\t類別名稱\t改之前\t改之後\t證據句")
    for line in lines:
        print(line)
    print(f"類別警告有變的 {len(lines)} 類（{len(category_changes)} 筆獎學金）；倒退 {category_regressions} 類")
    if regressions or category_regressions:
        print("有原本通過、改後不通過的列或類別，不寫入")
        return 1
    if not args.apply:
        print("只出報告（--dry-run）；要寫入請加 --apply")
        return 0
    backup = args.backup or BACKUP_DIR / f"recheck-degrees-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    # 先備份舊值，再寫入
    saved_values: dict[str, dict[str, Any]] = {str(i): {"degrees": old} for i, (_, old) in changes.items()}
    for i, (row, _) in category_changes.items():
        saved_values.setdefault(str(i), {})["categories"] = row.extracted["verification"].get("categories", {})
    backup.write_text(json.dumps(saved_values, ensure_ascii=False), encoding="utf-8")
    for row, _ in changes.values():
        set_verification(row, {"degrees": "supported"})
    for row, new_categories in category_changes.values():
        set_verification(row, {"categories": new_categories})
    session.flush()
    print(f"已寫入 {len(changes.keys() | category_changes.keys())} 筆；備份在 {backup}")
    return 0


def set_verification(row: Scholarship, changed: dict[str, Any]) -> None:
    # 不寫變更紀錄（Change）：變更紀錄只記 changes.IMPORTANT_FIELDS 的欄位（學位清單、國籍、申請期等），
    # 核對結果 verification 不在裡面；這裡也不改學位清單本身，和 extract.recheck_rules 的做法一樣
    verification = {**row.extracted.get("verification", {}), **changed}
    row.extracted = {**row.extracted, "verification": verification}  # JSONB 整個重新指定


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
