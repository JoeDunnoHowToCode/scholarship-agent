"""看懂搜尋字（#112）：把「德國碩士 資工」拆成國家篩選、學位篩選，剩下的字才做關鍵字搜尋。

例子：
- 「德國」→ 國家 DE，剩下的字 ""（只套篩選）
- 「德國碩士」→ 國家 DE、學位 master，剩下的字 ""（沒有空格也認得）
- 「Germany data science」→ 國家 DE，剩下的字 "data science"
"""

import re
from dataclasses import dataclass

from app.features.scholarships import countries


@dataclass
class Understood:
    country: str | None  # 認出的國碼，例如 DE；沒有就是 None
    degree: str | None  # 認出的學位代碼：bachelor、master、phd
    q: str  # 拿掉認出來的字之後，剩下要做關鍵字搜尋的字


# 學位的說法 → 學位代碼（和 schemas.Degree、前端 DEGREE_NAMES 同一組代碼）；英文要整個字相符
DEGREE_WORDS = {
    "學士": "bachelor", "大學": "bachelor", "bachelor": "bachelor", "bachelors": "bachelor", "undergraduate": "bachelor",
    "碩士": "master", "研究所": "master", "master": "master", "masters": "master", "msc": "master",
    "博士": "phd", "phd": "phd", "ph.d": "phd", "ph.d.": "phd", "doctoral": "phd", "doctorate": "phd",
}


def country_names(codes: list[str]) -> dict[str, str]:
    """寫法 → 國碼。中文名和網頁上顯示的一樣（country_list 用的 chinese_name），英文名用 names_for（例如 Germany、UK）。"""
    names: dict[str, str] = {}
    for code in codes:
        names[countries.chinese_name(code)] = code
        for name in countries.names_for(code):
            names[name.lower()] = code
    return names


def _pattern(word: str) -> str:
    # 英文字要整個字相符（不然 "uk" 會配到 "ukraine"）；中文沒有空格，直接找子字串
    escaped = re.escape(word)
    return rf"(?<![a-z]){escaped}(?![a-z])" if word.isascii() else escaped


def _take(text: str, words: dict[str, str]) -> tuple[str | None, str]:
    """在 text 裡找第一個認得的寫法，回傳（對應的值, 拿掉那個寫法後的 text）。長的寫法先找，「印度尼西亞」不會被當成「印度」。"""
    for word in sorted(words, key=len, reverse=True):
        found = re.search(_pattern(word), text, flags=re.IGNORECASE)
        if found:
            return words[word], text[: found.start()] + " " + text[found.end() :]
    return None, text


def understand(q: str, codes: list[str]) -> Understood:
    """codes：資料裡出現過的留學國家；只認這些，和列表頁的國家選單一致。"""
    country, rest = _take(q, country_names(codes))
    degree, rest = _take(rest, DEGREE_WORDS)
    return Understood(country=country, degree=degree, q=" ".join(rest.split()))
