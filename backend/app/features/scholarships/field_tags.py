"""領域分類對照表（#134，ADR-165）：把 AI 抽取的英文領域（自由填寫，約 800 種寫法）換成固定的中文分類。

例：["AI", "Business Administration"] → ["人工智慧", "商管"]
分類不存進資料庫，每次用 fields 算；改了規則馬上生效，不用回填。
"""

import re

# 分類 → 英文關鍵字（正規表示式的片段；比對時整個字相符、不分大小寫、結尾可多一個 s）
RULES: dict[str, list[str]] = {
    "人工智慧": ["artificial intelligence", "ai", "machine learning", "computer vision"],
    "商管": ["business"],
}

# 先編譯好：前後都要是字的邊界，ai 才不會配到 sustainable
_PATTERNS = {tag: re.compile(rf"\b(?:{'|'.join(words)})s?\b", re.IGNORECASE) for tag, words in RULES.items()}


def tags_for(fields: list[str]) -> list[str]:
    """一筆獎學金的領域 → 分類，依分類清單的順序、不重複。"""
    return [tag for tag, pattern in _PATTERNS.items() if any(pattern.search(field) for field in fields)]
