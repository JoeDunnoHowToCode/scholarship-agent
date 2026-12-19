"""判斷獎學金「綁在哪」（issue #108，docs/scholarship-scope-plan.md）：只用規則，不花 AI。"""

import re
from dataclasses import dataclass

# 外部出資單位的關鍵字：政府、基金會、地區、公司，加上常被學校網頁介紹的知名計畫（2026-12-19 實際資料）。
# \b 是「單字邊界」，避免 trust 對到 trustee 以外的字中間
EXTERNAL = re.compile(
    r"\b(ministry|minist[eè]re|ministerio|government|region of|r[ée]gion|foundation|fondation|fundaci[oó]n"
    r"|funda[cç][aã]o|fondazione|stiftung|trust|office|council|churches|ltd|limited|instituto|swedish institute"
    r"|infn|daad|ufa|franco-german|fulbright|chevening|commonwealth|colfuturo|aziz)\b|\.com\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Card:
    """判斷需要的欄位：卡片本身＋它的來源。"""

    name: str
    provider: str | None
    main: bool  # 是不是頁面的主角（key=main）
    programme_site: bool  # 來源是 Erasmus Mundus 學程網站（從 EACEA 目錄來的）
    official_kind: bool  # 來源的 kind 是政府或機構（不是大學網站）
    main_provider: str | None  # 同一個來源主角的提供者


def external(text: str | None) -> bool:
    """文字裡有外部出資單位的關鍵字。"""
    return bool(text and EXTERNAL.search(text))


def judge(card: Card) -> tuple[str, bool]:
    """回傳（tie, off_site）。依計畫的順序判斷，第一條成立就停。"""
    if card.programme_site:
        if card.main or "erasmus" in card.name.casefold():
            return "programme", False  # 規則 1、2
        if external(card.provider):
            return "portable", True  # 規則 3：學程網站只是線索頁
        return "programme", False  # 規則 5
    return "unclear", False
