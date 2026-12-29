"""安全清理超過指定天數且已合併 PR 的 `.screenshots/pr-<N>/`（只用 Python 標準函式庫）。

預設為乾跑（只列清單與可釋放 MB），明確加上 `--apply` 才會刪除。
只會刪除同時符合以下條件的資料夾：
1. 名稱符合 `pr-<純數字>`（不含 `pr-121-before`、`pr-preview-stage3` 等），且不是符號連結
2. `gh pr list --state merged --limit 1000 --json number,mergedAt` 查得到已合併紀錄
3. `mergedAt` 距今超過 `--days`（預設 14 天）
不會動 Orca 的 `chat-scratch`。
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

_PR_DIR_RE = re.compile(r"^pr-([0-9]+)$")
_GH_TIMEOUT_SECONDS = 30


class GhLookupError(RuntimeError):
    """查詢 GitHub 已合併 PR 清單失敗時拋出；呼叫端須跳過所有刪除。"""


@dataclass(frozen=True)
class RemovableDir:
    path: Path
    pr_number: int
    merged_at: datetime
    size_bytes: int


@dataclass(frozen=True)
class Plan:
    removable: list[RemovableDir]
    skipped: list[tuple[Path, str]]

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.removable)


def _dir_size_bytes(folder: Path) -> int:
    total = 0
    for item in folder.rglob("*"):
        # 略過符號連結，避免重複計算或走出截圖資料夾
        if item.is_symlink() or not item.is_file():
            continue
        try:
            total += item.stat().st_size
        except OSError:
            continue
    return total


def _format_mb(size_bytes: int) -> str:
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _parse_iso_utc(raw: str | None) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def plan_cleanup(
    screenshots_root: Path,
    merged_prs: dict[int, str],
    *,
    days: int = 14,
    now: datetime | None = None,
) -> Plan:
    """純函式：依命名、已合併狀態與超過天數條件，分類可刪與跳過的資料夾。"""
    current = now if now is not None else datetime.now(UTC)
    threshold = timedelta(days=days)
    removable: list[RemovableDir] = []
    skipped: list[tuple[Path, str]] = []

    if not screenshots_root.exists():
        return Plan(removable=removable, skipped=skipped)

    for entry in sorted(screenshots_root.iterdir(), key=lambda p: p.name):
        if entry.is_symlink():
            skipped.append((entry, "符號連結，不處理"))
            continue
        if not entry.is_dir():
            continue

        match = _PR_DIR_RE.fullmatch(entry.name)
        if not match:
            skipped.append((entry, "非 pr-<純數字> 格式"))
            continue

        pr_number = int(match.group(1))
        if pr_number not in merged_prs:
            skipped.append((entry, "查無已合併紀錄或尚未合併"))
            continue

        merged_at = _parse_iso_utc(merged_prs[pr_number])
        if merged_at is None:
            skipped.append((entry, "mergedAt 格式無效或缺失"))
            continue

        age = current - merged_at
        if age <= threshold:
            skipped.append((entry, f"合併未超過 {days} 天（目前 {max(age.days, 0)} 天）"))
            continue

        removable.append(
            RemovableDir(
                path=entry,
                pr_number=pr_number,
                merged_at=merged_at,
                size_bytes=_dir_size_bytes(entry),
            )
        )

    return Plan(removable=removable, skipped=skipped)


# ---- 以下為實際操作本機檔案與 gh CLI 的入口 ----


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _screenshots_root() -> Path:
    common_dir = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return Path(common_dir).parent / ".screenshots"


def _fetch_merged_prs() -> dict[int, str]:
    cmd = ["gh", "pr", "list", "--state", "merged", "--limit", "1000", "--json", "number,mergedAt"]
    try:
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
            timeout=_GH_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        raise GhLookupError("找不到 gh CLI") from exc
    except subprocess.TimeoutExpired as exc:
        raise GhLookupError(f"gh 查詢逾時（超過 {_GH_TIMEOUT_SECONDS} 秒）") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise GhLookupError(f"gh 執行失敗（exit {exc.returncode}）：{detail}") from exc

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise GhLookupError(f"gh 回傳不是合法 JSON：{exc}") from exc

    if not isinstance(payload, list):
        raise GhLookupError("gh 回傳格式異常（預期為陣列）")

    merged: dict[int, str] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        number = row.get("number")
        merged_at = row.get("mergedAt")
        # Python 中 bool 是 int 子類別，需明確排除
        if isinstance(number, int) and not isinstance(number, bool):
            merged[number] = merged_at if isinstance(merged_at, str) else ""
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="安全清理超過指定天數且已合併 PR 的 .screenshots/pr-<N>/")
    parser.add_argument("--days", type=int, default=14, help="只清理合併超過幾天以上的資料夾（預設 14）")
    parser.add_argument("--apply", action="store_true", help="明確加上此參數才會實際刪除（預設乾跑）")
    args = parser.parse_args(argv)

    if args.days < 0:
        print(f"[screenshot-cleanup] 錯誤：--days 不可為負數（收到 {args.days}）", file=sys.stderr)
        return 2

    root = _screenshots_root()
    if not root.exists():
        print(f"[screenshot-cleanup] 找不到 {root}，無可清理項目（可釋放 0.00 MB）")
        return 0

    try:
        merged_prs = _fetch_merged_prs()
    except GhLookupError as exc:
        print(f"[screenshot-cleanup] 錯誤：{exc}；已跳過所有資料夾，未刪除任何檔案", file=sys.stderr)
        return 1

    plan = plan_cleanup(root, merged_prs, days=args.days, now=_utc_now())

    for path, reason in plan.skipped:
        print(f"[screenshot-cleanup] 跳過 {path.name}（{reason}）")

    resolved_root = root.resolve()
    mode_label = "刪除" if args.apply else "乾跑"
    for item in plan.removable:
        merged_date = item.merged_at.strftime("%Y-%m-%d")
        size_text = _format_mb(item.size_bytes)
        if not args.apply:
            print(f"[screenshot-cleanup] ({mode_label}) 可刪除 {item.path.name}（合併於 {merged_date}，{size_text}）")
            continue
        # 雙重確認目標直接位於 .screenshots 之下，避免路徑異常誤刪
        if item.path.is_symlink() or item.path.resolve().parent != resolved_root:
            print(f"[screenshot-cleanup] 跳過 {item.path.name}（路徑安全檢查未通過）")
            continue
        try:
            shutil.rmtree(item.path)
            print(f"[screenshot-cleanup] 已刪除 {item.path.name}（合併於 {merged_date}，釋放 {size_text}）")
        except OSError as exc:
            print(f"[screenshot-cleanup] 警告：刪除 {item.path.name} 失敗（{exc}）", file=sys.stderr)

    print(
        f"[screenshot-cleanup] ({mode_label}) 符合條件 {len(plan.removable)} 個，跳過 {len(plan.skipped)} 個，"
        f"可釋放 {_format_mb(plan.total_bytes)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
