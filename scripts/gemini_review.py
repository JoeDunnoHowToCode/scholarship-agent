"""Gemini PR 單次審查腳本（只用 Python 標準函式庫，對齊 scripts/pr_policy.py）。"""

import json
import re
from typing import Any

# 這些 lockfile 動輒數千行，送進 AI 會浪費 TPM 且沒有審查價值
_EXCLUDED_SUFFIXES = ("uv.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")
_DIFF_HEADER = re.compile(r"(?=^diff --git )", re.MULTILINE)
_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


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


def extract_json(raw: str) -> dict[str, Any]:
    """從 Gemini 回傳文字擷取 JSON 物件；支援純 JSON 或 ```json``` 區塊。"""
    text = raw.strip()
    if not text:
        raise ValueError("Gemini 回傳為空")
    match = _JSON_FENCE.search(text)
    candidate = match.group(1) if match else text
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"無法解析 Gemini JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Gemini 回傳的 JSON 根節點必須是物件")
    return parsed
