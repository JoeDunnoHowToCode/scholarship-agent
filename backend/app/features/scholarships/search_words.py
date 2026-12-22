"""看懂搜尋字（#112）：把「德國碩士 資工」拆成國家篩選、學位篩選，剩下的字才做關鍵字搜尋。

例子：
- 「德國」→ 國家 DE，剩下的字 ""（只套篩選）
- 「德國碩士」→ 國家 DE、學位 master，剩下的字 ""（沒有空格也認得）
- 「Germany data science」→ 國家 DE，剩下的字 "data science"
"""

import re
from dataclasses import dataclass

from app.features.scholarships import countries, field_tags


@dataclass
class Understood:
    country: str | None  # 認出的國碼，例如 DE；沒有就是 None
    degree: str | None  # 認出的學位代碼：bachelor、master、phd
    q: str  # 拿掉國家、學位之後留在搜尋框的字（領域說法還在裡面）
    tags: list[str]  # 認出的領域分類（#134），例如 ["人工智慧"]
    keywords: str  # q 再拿掉領域說法之後的字；空字串表示不用做關鍵字比對
    fields: list[str]  # 剩下的字裡有中文領域時，對應的英文說法（一起拿去比對領域與名稱）


# 學位的說法 → 學位代碼（和 schemas.Degree、前端 DEGREE_NAMES 同一組代碼）；英文要整個字相符
DEGREE_WORDS = {
    "學士": "bachelor", "大學": "bachelor", "bachelor": "bachelor", "bachelors": "bachelor", "undergraduate": "bachelor",
    "碩士": "master", "研究所": "master", "master": "master", "masters": "master", "msc": "master",
    "博士": "phd", "phd": "phd", "ph.d": "phd", "ph.d.": "phd", "doctoral": "phd", "doctorate": "phd",
}


# 中文領域 → 英文說法（#112）。獎學金的 fields 大多是英文，搜中文時改用這些英文一起比對領域、名稱、提供單位。
# 涵蓋哪些詞：依 2026-12-20 統計 fields 裡最常出現的英文詞（engineering 74 筆、management 27、physics 25…，見 PR #112）。
# 加新詞：在下面加一行「"中文": ["english", ...]」；英文用小寫，比對時整個字相符（art 不會配到 artificial），結尾可多一個 s。
FIELD_WORDS = {
    "工程": ["engineering"],
    "資工": ["computer science", "informatics", "computer engineering"],
    "資訊": ["computer science", "informatics", "information technology"],
    "電腦": ["computer science", "computer engineering"],
    "人工智慧": ["artificial intelligence"],
    "資料科學": ["data science"],
    "數據": ["data science"],
    "物理": ["physics"],
    "化學": ["chemistry"],
    "化工": ["chemical engineering"],
    "材料": ["materials", "material"],
    "土木": ["civil engineering"],
    "機械": ["mechanical engineering"],
    "電機": ["electrical engineering", "electronic engineering"],
    "經濟": ["economics"],
    "商管": ["business", "management"],
    "企管": ["business administration", "management"],
    "管理": ["management"],
    "財金": ["finance"],
    "金融": ["finance"],
    "行銷": ["marketing"],
    "法律": ["law"],
    "歷史": ["history"],
    "數學": ["mathematics"],
    "社會": ["social sciences", "sociology"],
    "心理": ["psychology"],
    "生物": ["biology", "life sciences", "biochemistry"],
    "醫學": ["medicine", "medical"],
    "建築": ["architecture"],
    "環境": ["environment", "environmental", "sustainability"],
    "永續": ["sustainability", "sustainable"],
    "政治": ["political science", "politics"],
    "國際關係": ["international relations"],
    "藝術": ["art", "fine arts", "design"],
    "設計": ["design"],
    "教育": ["education"],
    "傳播": ["media", "communication"],
    "媒體": ["media"],
    "語言": ["linguistics", "languages"],
    "人文": ["humanities"],
    "能源": ["energy"],
    "光電": ["photonics", "optics"],
    "公衛": ["public health"],
    "都市": ["urban planning", "urban"],
    "文化": ["cultural studies", "heritage"],
}


def field_words(text: str) -> list[str]:
    """text 裡每個認得的中文領域，換成英文說法（去掉重複，保留順序）。"""
    found = [english for chinese, words in FIELD_WORDS.items() if chinese in text for english in words]
    return list(dict.fromkeys(found))


# 忽略的字：整個網站都是給台灣學生找獎學金的，這些字不當國家也不當關鍵字
IGNORED_WORDS = ["台灣", "臺灣", "獎學金"]


# 最籠統的那一類：有認出更細的領域時就不用它
GENERAL_ENGINEERING = "工程（綜合）"
# 兩個領域中間的連接詞，例如「AI 與 法律」
CONNECTORS = {"與", "和", "及", "或", "跟"}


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


def _take_tags(text: str) -> tuple[list[str], str]:
    """找出 text 裡全部的領域說法，回傳（分類, 剩下的字）。例：「AI 與 應用數學 Eiffel」→（[人工智慧, 數學], "Eiffel"）。"""
    words = {word: tag for tag, listed in field_tags.SEARCH_WORDS.items() for word in listed}
    tags: list[str] = []
    left: list[str] = []
    for token in text.split():
        rest, before = token, len(tags)
        while True:
            tag, rest = _take(rest, words)
            if tag is None:
                break
            tags.append(tag)
        # 和領域說法連在一起的中文（應用數學的「應用」）與標點不當關鍵字，連在一起的英文數字才留；沒認出領域的字原樣保留
        left.append(" ".join(re.findall(r"[A-Za-z0-9]+", rest)) if len(tags) > before else token)
    if len(set(tags)) > 1:
        tags = [tag for tag in tags if tag != GENERAL_ENGINEERING]  # 「機械工程」是機械，不用再要求工程（綜合）
    if tags:
        left = [word for word in left if word not in CONNECTORS]
    return list(dict.fromkeys(tags)), " ".join(" ".join(left).split())


def understand(q: str, codes: list[str]) -> Understood:
    """codes：資料裡出現過的留學國家；只認這些，和列表頁的國家選單一致。"""
    for word in IGNORED_WORDS:
        q = q.replace(word, " ")
    country, rest = _take(q, country_names(codes))
    degree, rest = _take(rest, DEGREE_WORDS)
    rest = " ".join(rest.split())
    tags, keywords = _take_tags(rest)
    return Understood(country=country, degree=degree, q=rest, tags=tags, keywords=keywords, fields=field_words(rest))
