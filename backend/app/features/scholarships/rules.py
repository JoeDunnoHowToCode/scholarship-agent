"""抽取結果的程式檢查（ADR-045）：不花 AI 費用，擋下模型每次都會犯的錯。"""

import re
import unicodedata
from typing import Any, Literal

from app.features.documents.checks import quote_in_source
from app.features.scholarships.schemas import AmountDraft

ROC_OFFSET = 1911  # 民國年 + 1911 = 西元年


def _normalize(text: str) -> str:
    """全形轉半形（NFKC），去掉千分位逗號。"""
    return unicodedata.normalize("NFKC", text).replace(",", "")


def _has_number(number: int, text: str) -> bool:
    # 前後不能緊接著其他數字：找 2027 時，20270 不算
    return re.search(rf"(?<!\d){number}(?!\d)", _normalize(text)) is not None


def deadline_year_in_quote(year: int, quote: str | None) -> bool:
    """截止日的年份要寫在引用裡，不能是模型自己補的；民國年（例如 115 年）也算。"""
    if not quote:
        return False
    roc = re.search(rf"(?<!\d){year - ROC_OFFSET}\s*年", _normalize(quote))
    return _has_number(year, quote) or roc is not None


# 每種學位在原文裡常見的寫法（不分大小寫）
DEGREE_KEYWORDS = {
    "bachelor": re.compile(r"bachelor|undergraduate|\bB\.?Sc\b|\bBA\b|學士|大學部", re.IGNORECASE),
    "master": re.compile(
        r"master|\bM\.?Sc\b|\bMA\b|\bMBA\b|\bLL\.?M\b|碩士"
        # Erasmus Mundus 碩士學程的縮寫與正式名稱、英國的授課型碩士（issue #120）
        r"|\bEMJMD?\b|Erasmus Mundus joint (master'?s? )?degree|postgraduate\W{0,3}taught|taught postgraduate|\bPGT\b"
        # 單獨的 postgraduate 算碩士；postgraduate research 是博士，不算（issue #120 選 B）
        r"|postgraduate(?!\W{0,3}research)",
        re.IGNORECASE,
    ),
    "phd": re.compile(r"ph\.?\s?d|doctor|doctoral|博士|postgraduate\W{0,3}research|\bPGR\b", re.IGNORECASE),
}


# 「要先有學士才能申請」的入學條件句：這是碩士班的條件，只當成碩士的證據（issue #120）
_FIRST_DEGREE = r"(bachelor|undergraduate|first[- ]cycle)"
ENTRY_REQUIREMENT = re.compile(
    rf"\b(holds?|holders?|holding|obtain\w*|complet\w*)\b[^;\n]{{0,80}}?{_FIRST_DEGREE}"  # must hold a bachelor
    rf"|{_FIRST_DEGREE}[^;\n]{{0,80}}?degree[^;\n]{{0,200}}?(required|equivalent|ECTS)"  # bachelor degree (180 ECTS)
    rf"|(minimum|at least)[^;\n]{{0,40}}?{_FIRST_DEGREE}",  # a minimum three-year bachelor
    re.IGNORECASE,
)


def degree_supported(degree: str, quotes: list[str | None]) -> bool:
    """這個學位的關鍵字要出現在任一句引用裡（例如原文沒寫「學士」就不能填 bachelor）。
    碩士另外接受「要先有學士」的入學條件句。
    other（不是學士、碩士、博士的課程，ADR-107）沒有固定的關鍵字，程式不擋，交給核對的 AI。"""
    pattern = DEGREE_KEYWORDS.get(degree)
    # 官網用隱形連字號（U+00AD）斷字，例如「Mas­ter」，比對前先拿掉
    texts = [quote.replace("\u00ad", "") for quote in quotes if quote]
    if pattern is None or any(pattern.search(text) for text in texts):
        return True
    return degree == "master" and any(ENTRY_REQUIREMENT.search(text) for text in texts)


def degree_evidence_kind(degrees: list[str], quotes: list[str | None]) -> Literal["all", "partial", "none"]:
    """證據句支持幾個學位：全部、部分（至少一個有關鍵字的學位被支持）、完全沒提。
    other 沒有關鍵字（一律通過），不算「證據句有提到學位」。"""
    if all(degree_supported(d, quotes) for d in degrees):
        return "all"
    if any(d in DEGREE_KEYWORDS and degree_supported(d, quotes) for d in degrees):
        return "partial"
    return "none"


MAX_CATEGORY_NAME = 20  # 中文類別名稱最多幾個字；更長的通常是把國家清單當成名稱
MAX_CATEGORY_WORDS = 8  # 英文類別名稱最多幾個字（以空白分開的字）
CJK = re.compile(r"[\u4e00-\u9fff]")


def category_name_issue(name: str, source: str) -> str | None:
    """類別名稱的問題：太長、或原文裡找不到；沒問題回傳 None。"""
    too_long = (
        len(name) > MAX_CATEGORY_NAME if CJK.search(name) else len(name.split()) > MAX_CATEGORY_WORDS
    )
    if too_long:
        return "name_too_long"
    if not quote_in_source(name, source):
        return "name_not_in_source"
    return None


def number_in_source(number: int, source: str) -> bool:
    """名額這類數字要在原文找得到（1,400 和 1400 視為相同）。"""
    return _has_number(number, source)


def name_in_source(name: str, source: str) -> bool:
    """國名要在原文找得到（不分大小寫，整個字比對：Niger 不會因為 Nigeria 而通過）。"""
    pattern = rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])"
    return re.search(pattern, _normalize(source), re.IGNORECASE) is not None


def quota_sum_mismatch(total: int | None, quotas: list[int | None]) -> bool:
    """原文寫了總名額、每個類別也都有名額時，加總要相等；資料不齊就不比。"""
    if total is None or not quotas or any(quota is None for quota in quotas):
        return False
    return sum(quota for quota in quotas if quota is not None) != total


# Erasmus+ 的「Programme countries」（現在也寫成「歐盟成員國與關聯第三國」）：歐盟 27 國加 6 個關聯國
# 「Partner countries」（未關聯的第三國）就是這 33 國以外的國家，台灣屬於這一類
ERASMUS_PROGRAMME_COUNTRIES = (  # ISO 3166-1 國碼（ADR-054）
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
    "IS", "LI", "NO", "MK", "RS", "TR",
)
# 歐盟 27 國＋EEA 3 國＋瑞士：原文常用「non-EU/EEA/Swiss」一次排除這一群，不會寫出每個國名
# （extract-13 讓 AI 把這種寫法存成 excluded 並列出國碼；docs/extraction-fix-plan.md「Claude 自行決定」第 11 點）
EU_EEA_CH = (
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
    "IS", "LI", "NO", "CH",
)
EU_GROUP = re.compile(r"\bEU\b|\bEEA\b|European Union|European Economic Area|Switzerland|Swiss|歐盟|歐洲經濟區", re.IGNORECASE)


def excluded_as_group(scope: str, evidence: str | None) -> tuple[str, ...]:
    """原文用「歐盟／EEA」一次排除時，這些國碼不用逐一在原文找到國名；其他情況回傳空的。"""
    if scope == "excluded" and evidence and EU_GROUP.search(evidence):
        return EU_EEA_CH
    return ()


NOT_ASSOCIATED = re.compile(r"(not|non-)\s*associated[^,.;]*", re.IGNORECASE)
PARTNER_WORD = re.compile(r"\bpartner\b", re.IGNORECASE)
PROGRAMME_WORD = re.compile(r"\bprogram(me)?\b|associated to the", re.IGNORECASE)


def erasmus_group(text: str) -> Literal["programme", "partner"] | None:
    """從截止日的說明判斷是 Erasmus+ 的哪一群申請人；兩群都寫（適用所有人）或都沒寫就回傳 None。"""
    if not re.search(r"countr|associated", text, re.IGNORECASE):
        return None  # 沒提到國家（例如「Erasmus Mundus Programme scholarship」），不是在講申請人分群
    # 「not associated to the Programme」是 partner；先拿掉這段，裡面的 Programme 才不會被當成 programme
    partner = NOT_ASSOCIATED.search(text) is not None or PARTNER_WORD.search(text) is not None
    programme = PROGRAMME_WORD.search(NOT_ASSOCIATED.sub("", text)) is not None
    if partner == programme:
        return None
    return "partner" if partner else "programme"


def window_nationality(scope: str, countries: list[str], text: str) -> tuple[str, list[str]]:
    """申請期的國籍範圍：說明寫了 Erasmus+ 的 Programme／Partner countries，就用固定的 33 國清單，
    不用 AI 列的（AI 把「其他所有國家」列成長清單時會漏國家，例如學程 65 漏了台灣）。"""
    group = erasmus_group(text)
    if group is None:
        return scope, countries
    return ("listed" if group == "programme" else "excluded"), list(ERASMUS_PROGRAMME_COUNTRIES)


# 總額可以是每月乘上幾個月、每年乘上幾年（docs/extraction-fix-plan.md「Claude 自行決定」第 5 點）
TIMES = {"month": (2, 48), "year": (2, 6)}


def redundant_totals(amounts: list[AmountDraft]) -> list[AmountDraft]:
    """同一筆錢列兩次（ADR-103）：總額剛好等於每月（或每年）乘上幾個月（幾年）時，總額是重複的，拿掉。

    用途、幣別要一樣；適用對象一樣或其中一筆沒寫（兩群人各拿各的就不算重複）。
    """
    def same_money(total: AmountDraft, part: AmountDraft) -> bool:
        if part.value is None or total.value is None or part.value <= 0:
            return False  # 只有百分比的（ADR-107）沒有數字可以比
        if (part.kind, part.currency.upper()) != (total.kind, total.currency.upper()):
            return False
        if part.applies_to and total.applies_to and part.applies_to.strip().lower() != total.applies_to.strip().lower():
            return False
        times = total.value / part.value
        low, high = TIMES[part.period]
        return times.is_integer() and low <= times <= high

    return [
        a for a in amounts
        if not (a.period == "total" and any(p.period in TIMES and same_money(a, p) for p in amounts))
    ]


# 漏抽偵測（ADR-119，總檢查 C1 第 6 種）：截止字樣前後 150 字內有日期，抽取卻一個日期都沒有
_MONTH = r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(t(ember)?)?|oct(ober)?|nov(ember)?|dec(ember)?)"
_DATE = re.compile(
    rf"\b\d{{1,2}}(st|nd|rd|th)?\.?\s+(of\s+)?{_MONTH}\b|\b{_MONTH}\.?\s+\d{{1,2}}(st|nd|rd|th)?\b"
    r"|\b\d{1,2}[./]\d{1,2}[./]20\d\d\b|\b20\d\d-\d\d-\d\d\b",
    re.IGNORECASE,
)
_DEADLINE = re.compile(
    r"deadline|apply by|application period|applications? (open|close)|closing date|no later than|due date",
    re.IGNORECASE,
)
NEAR = 150  # 截止字樣前後幾個字內找日期（「Claude 自行決定」：段 7）


def missed_deadline(text: str, windows: list[Any]) -> str | None:
    """抽取沒有任何獎學金或入學日期、原文卻有「截止字樣＋日期」時，回傳那一段原文；否則 None。"""
    if any(getattr(w, "kind", "scholarship") in ("scholarship", "admission_only") for w in windows):
        return None
    for match in _DEADLINE.finditer(text):
        nearby = text[max(0, match.start() - NEAR): match.end() + NEAR]
        if _DATE.search(nearby):
            return " ".join(nearby.split())
    return None
