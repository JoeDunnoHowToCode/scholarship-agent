"""用 pdfplumber 抽出的原始文字，檢查 Gemini 的 PDF 轉錄稿有沒有寫錯（ADR-037）。"""

import re
import unicodedata

# 刪節號：連續三個以上的半形點（句點後接刪節號會有四個），或一個「…」
ELLIPSIS = re.compile(r"\.{3,}|…")

# 數字：可以帶千分位逗號或小數點，例如 16,000、25.5
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

# 句尾標點（全形的先被 NFKC 轉成半形）：整句引用的最後多了這些，不算和原文不同（issue #149）
FINAL_PUNCTUATION = ".,;:!?。、"


def _normalize(text: str) -> str:
    """全形轉半形（NFKC）、不分大小寫，再去掉所有空白和換行。"""
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def quote_in_source(quote: str, source: str) -> bool:
    """引用是否真的出現在原文；引用裡用刪節號省略的部分，每一截都要依序出現。
    大小寫與整句引用的句尾標點不同也算（issue #149）。"""
    normalized_quote, normalized_source = _normalize(quote), _normalize(source)
    if _parts_in_order(normalized_quote, normalized_source):
        return True
    trimmed = normalized_quote.rstrip(FINAL_PUNCTUATION)
    # 拿掉句尾標點再找一次；最後是數字時，原文的數字也要剛好在這裡結束（「1 月 1」不能對到「1 月 15」）
    return trimmed != normalized_quote and _parts_in_order(trimmed, normalized_source, r"(?![.,]?\d)")


def surrounding(quote: str, source: str, before: int = 500, after: int = 200) -> str:
    """引用在原文裡的前後文，換行寫成「 | 」排成一行（issue #162）：引用上面的標題常寫著是哪一筆獎學金。
    只找引用的第一截；表格的字交錯排列、整句找不到時回傳空字串。"""
    chars: list[str] = []
    positions: list[int] = []  # 正規化後的每個字，在原文的哪個位置
    for index, char in enumerate(source):
        for normal in _normalize(char):
            chars.append(normal)
            positions.append(index)
    part = next((p for p in ELLIPSIS.split(_normalize(quote).rstrip(FINAL_PUNCTUATION)) if p), "")
    found = "".join(chars).find(part)
    if not part or found < 0:
        return ""
    start, end = positions[found], positions[found + len(part) - 1] + 1
    lines = source[max(0, start - before) : end + after].splitlines()
    return " | ".join(" ".join(line.split()) for line in lines if line.strip())


def _parts_in_order(quote: str, source: str, number_end: str = "") -> bool:
    """用刪節號切開的每一截依序出現在原文；number_end 是最後一截以數字結尾時，後面要符合的條件。"""
    parts = [part for part in ELLIPSIS.split(quote) if part]
    position = 0
    for index, part in enumerate(parts):
        ends_with_number = index == len(parts) - 1 and part[-1].isdigit()
        pattern = re.compile(re.escape(part) + (number_end if ends_with_number else ""))
        found = pattern.search(source, position)
        if found is None:
            return False
        # 下一截要從這一截的結尾之後開始找，才能確認順序
        position = found.end()
    return bool(parts)


# 表格引用的每一截至少幾個字、下一截要在上一截結尾後幾個字內出現
MIN_FRAGMENT = 6
FRAGMENT_WINDOW = 300


def quote_in_table_text(quote: str, source: str) -> bool:
    """表格版的引用核對：pdfplumber 會把表格左右兩欄的字交錯排在一起，
    所以允許引用被切成幾截，但每一截至少 6 個字、依序出現，而且下一截就在附近。"""
    remaining = _normalize(quote)
    normalized_source = _normalize(source)
    if not remaining:
        return False
    position = 0
    first = True
    while remaining:
        # 第一截可以在原文任何地方；之後每一截只在上一截結尾後的附近找
        region = normalized_source[position:] if first else normalized_source[
            position : position + FRAGMENT_WINDOW + len(remaining)
        ]
        # 從最長的開頭往短的試，找到最長、而且原文裡有的那一截。
        # 每一截至少 6 個字；只有第一截在整句不到 6 個字時例外。最後剩不到 6 個字就算找不到，
        # 不然「15」的「5」只要附近有別的「5」就會被當成找到（第 8 天發現）
        shortest = min(MIN_FRAGMENT, len(remaining)) if first else MIN_FRAGMENT
        for length in range(len(remaining), shortest - 1, -1):
            found = region.find(remaining[:length])
            if found != -1 and (first or found <= FRAGMENT_WINDOW):
                break
        else:
            return False
        position += found + length
        remaining = remaining[length:]
        first = False
    return True


def unverified_numbers(transcript: str, raw: str) -> list[str]:
    """列出轉錄稿裡、原始文字找不到的數字（逗號不算，所以 1,400 和 1400 視為相同）。"""
    numbers = [
        number.replace(",", "")
        for number in NUMBER.findall(unicodedata.normalize("NFKC", transcript))
    ]
    normalized_raw = _normalize(raw).replace(",", "")
    missing = [number for number in numbers if number not in normalized_raw]
    # dict.fromkeys 去掉重複，同時保留第一次出現的順序
    return list(dict.fromkeys(missing))
