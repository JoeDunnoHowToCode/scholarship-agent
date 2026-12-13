"""Gemini PR 單次審查腳本（只用 Python 標準函式庫，對齊 scripts/pr_policy.py）。"""

import re

# 這些 lockfile 動輒數千行，送進 AI 會浪費 TPM 且沒有審查價值
_EXCLUDED_SUFFIXES = ("uv.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")
_DIFF_HEADER = re.compile(r"(?=^diff --git )", re.MULTILINE)


def filter_diff(raw_diff: str, max_chars: int = 120_000) -> str:
    """移除 lockfile 的 diff 區塊，並在總長度超過 max_chars 時截斷以防撞 250K TPM。"""
    chunks = [c for c in _DIFF_HEADER.split(raw_diff) if c]
    kept: list[str] = []
    for chunk in chunks:
        first_line = chunk.splitlines()[0] if chunk else ""
        # diff --git a/<path> b/<path>
        parts = first_line.split()
        target = parts[3][2:] if len(parts) >= 4 and parts[3].startswith("b/") else ""
        if target.endswith(_EXCLUDED_SUFFIXES):
            continue
        kept.append(chunk)
    combined = "".join(kept)
    if len(combined) > max_chars:
        return combined[:max_chars] + "\n... [truncated]\n"
    return combined
