"""Antigravity PreInvocation hook：安全自動快轉乾淨的 main 分支（只用 Python 標準函式庫）。"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TextIO

DEFAULT_COOLDOWN_SECONDS = 600
DEFAULT_FETCH_TIMEOUT = 6.0


@dataclass(frozen=True)
class SyncResult:
    status: Literal["skipped", "up_to_date", "updated", "diverged", "error"]
    message: str | None = None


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
                response = handle_hook(parsed, target_root)
    except (json.JSONDecodeError, OSError, ValueError):
        # 勾點失敗絕不卡住主對話（fail-open），靜默回傳空物件
        response = {}

    out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
    out_stream.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
