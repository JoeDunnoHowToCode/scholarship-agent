"""把公開的獎學金資料同步到雲端資料庫（issue #178、ADR-170）。平常由每日檢查收尾後自動做，這個指令給手動用。

用法：
  uv run python scripts/publish_cloud.py                  試跑：只列出每張表的筆數與差異，不寫入
  uv run python scripts/publish_cloud.py --apply          寫入，並把雲端搜不到的字帶回本機
  uv run python scripts/publish_cloud.py --apply --force  訪客看得到的筆數少了兩成以上也照寫

雲端資料庫的連線網址放在 backend/.env.cloud 的 CLOUD_DATABASE_DIRECT_URL（Neon 給的 direct，不是 pooled）。
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.features.publish.cloud import (
    PublishError,
    carry_back_misses,
    cloud_engine,
    publish,
)
from app.shared.db import engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把公開資料同步到雲端資料庫")
    parser.add_argument("--apply", action="store_true", help="寫入；沒加就是試跑")
    parser.add_argument("--force", action="store_true", help="跳過筆數保護")
    args = parser.parse_args(argv)
    try:
        cloud = cloud_engine()
        if cloud is None:
            print("還沒設定：在 backend/.env.cloud 寫 CLOUD_DATABASE_DIRECT_URL=<Neon 的 direct 連線網址>", file=sys.stderr)
            return 1
        report = publish(engine, cloud, apply=args.apply, force=args.force)
        print(f"訪客看得到：本機 {report.visible_local} 筆，雲端原本 {report.visible_cloud} 筆")
        for t in report.tables:
            print(f"{t.name:24} 本機 {t.local:>6}  雲端 {t.cloud:>6}  新增 {t.added:>6}  更新 {t.changed:>6}  刪除 {t.removed:>6}")
        if not args.apply:
            if report.too_few:
                print("注意：看得到的筆數少了兩成以上，要加 --force 才會寫入")
            print("這是試跑，沒有寫入；確認後加 --apply")
            return 0
        print(f"已同步；帶回 {carry_back_misses(engine, cloud)} 個搜不到的字")
    except PublishError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
