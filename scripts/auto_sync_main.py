"""Antigravity PreInvocation hook：安全自動快轉乾淨的 main 分支（只用 Python 標準函式庫）。"""

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TextIO

DEFAULT_COOLDOWN_SECONDS = 600
DEFAULT_FETCH_TIMEOUT = 6.0
_STAMP_FILENAME = ".auto-sync-main-ts"
_IN_PROGRESS_MARKERS = ("MERGE_HEAD", "REBASE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD")


@dataclass(frozen=True)
class SyncResult:
    status: Literal["skipped", "up_to_date", "updated", "diverged", "error"]
    message: str | None = None


def _git(*args: str, cwd: Path, timeout: float = DEFAULT_FETCH_TIMEOUT) -> str:
    """執行 git 指令並關閉終端機密碼提示，避免在無互動的 hook 內卡住。"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        timeout=timeout,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _resolve_git_dir(repo_root: Path) -> Path | None:
    try:
        raw = _git("rev-parse", "--absolute-git-dir", cwd=repo_root)
    except (subprocess.SubprocessError, OSError):
        return None
    return Path(raw)


def _has_in_progress_operation(git_dir: Path) -> bool:
    return any((git_dir / marker).exists() for marker in _IN_PROGRESS_MARKERS)


def _read_stamp(stamp_path: Path) -> float | None:
    try:
        return float(stamp_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _write_stamp(stamp_path: Path, current_time: float) -> None:
    try:
        stamp_path.write_text(f"{current_time}\n", encoding="utf-8")
    except OSError:
        pass


def _env_cooldown() -> int:
    raw = os.environ.get("AUTO_SYNC_COOLDOWN_SECONDS", "").strip()
    if not raw:
        return DEFAULT_COOLDOWN_SECONDS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_COOLDOWN_SECONDS
    return value if value >= 0 else DEFAULT_COOLDOWN_SECONDS


def sync_main(
    repo_root: Path,
    *,
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    fetch_timeout: float = DEFAULT_FETCH_TIMEOUT,
    now: float | None = None,
) -> SyncResult:
    """檢查冷卻時間與三道安全鎖，並在符合條件時安全快轉乾淨的 main 分支。"""
    git_dir = _resolve_git_dir(repo_root)
    if git_dir is None:
        return SyncResult("skipped")

    current_time = now if now is not None else time.time()
    stamp_path = git_dir / _STAMP_FILENAME
    if cooldown_seconds > 0:
        last_ts = _read_stamp(stamp_path)
        if last_ts is not None and 0 <= current_time - last_ts < cooldown_seconds:
            return SyncResult("skipped")

    try:
        # 安全鎖 1：只在 main 分支執行（功能分支或 detached HEAD 一律跳過）
        branch = _git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo_root)
        if branch != "main":
            return SyncResult("skipped")

        # 安全鎖 2：避免在 merge / rebase / cherry-pick 進行中介入
        if _has_in_progress_operation(git_dir):
            return SyncResult("skipped")

        # 安全鎖 3：工作樹必須完全乾淨（無未提交修改也無未追蹤檔案）
        if _git("status", "--porcelain", cwd=repo_root):
            return SyncResult("skipped")

        # 安全鎖 4：必須設有 origin 遠端
        _git("remote", "get-url", "origin", cwd=repo_root)
    except (subprocess.SubprocessError, OSError):
        return SyncResult("skipped")

    # 寫在 .git/ 底下，不會污染工作樹；先記下時間戳，就算網路失敗也不會每輪重試
    _write_stamp(stamp_path, current_time)

    try:
        _git("fetch", "origin", "main", "--quiet", cwd=repo_root, timeout=fetch_timeout)
        counts = _git("rev-list", "--left-right", "--count", "HEAD...origin/main", cwd=repo_root)
        ahead_str, behind_str = counts.split()
        ahead, behind = int(ahead_str), int(behind_str)
        if ahead > 0 and behind > 0:
            return SyncResult(
                "diverged",
                f"[auto-sync-main] 本機 main 與 origin/main 分歧（領先 {ahead}、落後 {behind}），已跳過自動同步，請手動確認。",
            )
        if ahead == 0 and behind > 0:
            old_sha = _git("rev-parse", "--short=7", "HEAD", cwd=repo_root)
            _git("merge", "--ff-only", "origin/main", cwd=repo_root)
            new_sha = _git("rev-parse", "--short=7", "HEAD", cwd=repo_root)
            return SyncResult(
                "updated",
                f"[auto-sync-main] 已將 main 從 {old_sha} 快轉更新至 {new_sha}（更新 {behind} 個提交）",
            )
    except (subprocess.SubprocessError, OSError, ValueError):
        return SyncResult("error")

    return SyncResult("up_to_date")


def handle_hook(
    payload: dict[str, object],
    repo_root: Path,
    *,
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    fetch_timeout: float = DEFAULT_FETCH_TIMEOUT,
    now: float | None = None,
) -> dict[str, object]:
    """處理 PreInvocation 勾點輸入；回傳符合 PreInvocationHookResult 的字典。"""
    # 一輪對話可能有多次模型呼叫（invocationNum 0, 1, 2...）；只在第 0 次開頭檢查
    if payload.get("invocationNum", 0) != 0:
        return {}

    result = sync_main(
        repo_root,
        cooldown_seconds=cooldown_seconds,
        fetch_timeout=fetch_timeout,
        now=now,
    )
    if result.status in ("updated", "diverged") and result.message:
        return {"injectSteps": [{"systemMessage": {"systemMessage": result.message}}]}
    return {}


def main(
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    repo_root: Path | None = None,
) -> int:
    """CLI 進入點：從 stdin 讀 JSON、失敗一律 fail-open 輸出 {} 並回傳 0。"""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    target_root = repo_root if repo_root is not None else Path(__file__).resolve().parents[1]

    response: dict[str, object] = {}
    try:
        raw = in_stream.read().strip()
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                response = handle_hook(parsed, target_root, cooldown_seconds=_env_cooldown())
    except (json.JSONDecodeError, OSError, ValueError, subprocess.SubprocessError):
        # 勾點失敗絕不卡住主對話（fail-open），靜默回傳空物件
        response = {}

    out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
    out_stream.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
