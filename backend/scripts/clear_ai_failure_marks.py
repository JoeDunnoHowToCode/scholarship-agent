"""清掉因為 AI 失敗（LLMError）而誤標的「抓不到」（issue #163）。不呼叫 AI；網站真的抓不到的不動。

用法：
  uv run python scripts/clear_ai_failure_marks.py                 只列出會清掉哪些（預設，不寫入）
  uv run python scripts/clear_ai_failure_marks.py --apply         先備份要改的列，再寫入
  uv run python scripts/clear_ai_failure_marks.py --restore 檔案   用備份檔還原
"""

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.pipeline.errors import AI_FAILURE_PREFIX
from app.features.sources.models import Source
from app.shared.db import SessionLocal

BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "backups"  # 不進 git


def run(session: Session, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="清掉因為 AI 失敗而誤標的「抓不到」")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只列出）")
    parser.add_argument("--backup", type=Path, help="--apply 的備份檔路徑；不給就存到 data/backups/")
    parser.add_argument("--restore", type=Path, help="用備份檔還原")
    args = parser.parse_args(argv)

    if args.restore:
        saved: dict[str, dict[str, Any]] = json.loads(args.restore.read_text(encoding="utf-8"))
        for key, old in saved.items():
            source = session.get(Source, int(key))
            if source is not None:
                source.fail_days, source.last_error = old["fail_days"], old["last_error"]
                source.last_failed_on = date.fromisoformat(old["last_failed_on"])
                source.unreachable_since = date.fromisoformat(old["unreachable_since"])
        session.flush()
        print(f"已還原 {len(saved)} 個來源")
        return 0

    sources = session.scalars(
        select(Source)
        .where(Source.unreachable_since.is_not(None), Source.last_error.startswith(AI_FAILURE_PREFIX, autoescape=True))
        .order_by(Source.id)
    ).all()
    print("id\t名稱\t從哪天起標記\t失敗天數")
    for source in sources:
        print(f"{source.id}\t{source.name}\t{source.unreachable_since}\t{source.fail_days}")
    print(f"會清掉 {len(sources)} 個來源的標記")
    if not args.apply:
        print("只列出；要寫入請加 --apply")
        return 0
    backup = args.backup or BACKUP_DIR / f"clear-ai-failure-marks-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    # 先備份舊值，再寫入
    backup_values = {
        source.id: {
            "fail_days": source.fail_days, "last_failed_on": str(source.last_failed_on),
            "unreachable_since": str(source.unreachable_since), "last_error": source.last_error,
        }
        for source in sources
    }
    backup.write_text(json.dumps(backup_values, ensure_ascii=False), encoding="utf-8")
    for source in sources:
        source.fail_days, source.last_failed_on, source.unreachable_since, source.last_error = 0, None, None, None
    session.flush()
    print(f"已寫入 {len(sources)} 個；備份在 {backup}")
    return 0


def main() -> int:
    with SessionLocal() as session, session.begin():
        return run(session, sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
