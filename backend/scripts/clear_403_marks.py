"""清掉因為 403 被標記的來源，讓它們重新檢查（issue #176、ADR-169）。不連官網、不呼叫 AI。

用法：
  uv run python scripts/clear_403_marks.py           只列出會清掉哪些（預設，不寫入）
  uv run python scripts/clear_403_marks.py --apply   真的清掉

清掉後下一輪每日檢查會重抓；還是被擋的會自動標回來，所以不另外備份。
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.sources.models import Source
from app.shared.db import SessionLocal


def run(session: Session, argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description="清掉因為 403 被標記的來源")
    parser.add_argument("--apply", action="store_true", help="真的寫入（預設只列出）")
    args = parser.parse_args(argv)

    sources = session.scalars(
        select(Source).where(Source.enabled.is_(True), Source.manual_reason == "403").order_by(Source.id)
    ).all()
    print("id\t名稱\t網址\t原本哪天再試\t上次檢查")
    for source in sources:
        print(f"{source.id}\t{source.name}\t{source.url}\t{source.retry_on}\t{source.last_checked_at}")
    if not args.apply:
        print(f"會清掉 {len(sources)} 個來源的標記；只列出，要寫入請加 --apply")
        return
    for source in sources:
        # 上次檢查時間也清掉：不然每週、每月才看一次的來源，還要等好幾天才會重新檢查
        source.manual_reason, source.retry_on, source.last_checked_at = None, None, None
    session.flush()
    print(f"已清掉 {len(sources)} 個來源的標記")


def main() -> None:
    with SessionLocal() as session, session.begin():
        run(session, sys.argv[1:])


if __name__ == "__main__":
    main()
