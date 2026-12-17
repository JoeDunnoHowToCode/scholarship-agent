"""把本機快照增量上傳到 GCS，並核對每個檔案的雜湊（ADR-155）。

用法：uv run python scripts/sync_snapshots.py [--verify] [--snapshot-dir 路徑]

bucket 名稱寫在設定 GCS_SNAPSHOT_BUCKET。--verify 只核對、不上傳。
已經在 GCS 的檔案不重傳；同名但內容不同的不覆蓋，列出來並以失敗結束。
"""

import argparse
import base64
import hashlib
import mimetypes
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from google.api_core.exceptions import PreconditionFailed

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.core.storage import gcs
from app.features.sources.fetch import SNAPSHOT_DIR
from app.shared.settings import settings

WORKERS = 8  # 同時上傳幾個檔案


def md5(path: Path) -> str:
    """和 GCS 的 md5Hash 同一種寫法（base64），才能直接比。"""
    return base64.b64encode(hashlib.md5(path.read_bytes()).digest()).decode()


def compare(root: Path, bucket: Any, prefix: str) -> tuple[list[str], list[str], int]:
    """回傳（遠端缺少的, 內容不同的, 本機檔案總數）。列出遠端時就附上雜湊，不用逐一下載。"""
    remote = {blob.name.removeprefix(prefix): blob.md5_hash for blob in bucket.list_blobs(prefix=prefix)}
    local = sorted(
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file() and path.name != ".DS_Store"
    )
    missing = [key for key in local if key not in remote]
    different = [key for key in local if key in remote and remote[key] != md5(root / key)]
    return missing, different, len(local)


def upload(root: Path, bucket: Any, prefix: str, key: str) -> None:
    content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
    try:
        # if_generation_match=0：遠端還沒有這個檔案才寫，不會蓋掉別人剛傳的
        bucket.blob(prefix + key).upload_from_string(
            (root / key).read_bytes(), content_type=content_type, if_generation_match=0
        )
    except PreconditionFailed:
        pass  # 已經有了（例如上傳成功但回應中斷、自動重試）；內容對不對由最後的核對判斷


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把本機快照增量上傳到 GCS 並核對雜湊")
    parser.add_argument("--verify", action="store_true", help="只核對，不上傳")
    parser.add_argument("--snapshot-dir", type=Path, default=SNAPSHOT_DIR, help="本機快照資料夾")
    args = parser.parse_args(argv)
    if not settings.gcs_snapshot_bucket:
        sys.exit("要先在設定裡填 GCS_SNAPSHOT_BUCKET")
    bucket = gcs.open_bucket(settings.gcs_snapshot_bucket)
    prefix = gcs.object_prefix(settings.gcs_snapshot_prefix)

    missing, different, total = compare(args.snapshot_dir, bucket, prefix)
    if missing and not args.verify:
        with ThreadPoolExecutor(WORKERS) as pool:
            # list() 讓任何一個上傳的錯誤都丟出來，不會默默漏掉
            list(pool.map(lambda key: upload(args.snapshot_dir, bucket, prefix, key), missing))
        print(f"上傳 {len(missing)} 個")
        missing, different, total = compare(args.snapshot_dir, bucket, prefix)
    for label, keys in (("遠端缺少", missing), ("內容不同，沒有覆蓋", different)):
        for key in keys:
            print(f"{label}：{key}")
    print(f"本機 {total} 個檔案：一致 {total - len(missing) - len(different)}、缺少 {len(missing)}、不同 {len(different)}")
    return 1 if missing or different or not total else 0


if __name__ == "__main__":
    sys.exit(main())
