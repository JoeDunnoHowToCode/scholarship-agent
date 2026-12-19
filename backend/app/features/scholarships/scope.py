"""判斷獎學金「綁在哪」（issue #108，docs/scholarship-scope-plan.md）：只用規則，不花 AI。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    """判斷需要的欄位：卡片本身＋它的來源。"""

    name: str
    provider: str | None
    main: bool  # 是不是頁面的主角（key=main）
    programme_site: bool  # 來源是 Erasmus Mundus 學程網站（從 EACEA 目錄來的）
    official_kind: bool  # 來源的 kind 是政府或機構（不是大學網站）
    main_provider: str | None  # 同一個來源主角的提供者


def judge(card: Card) -> tuple[str, bool]:
    """回傳（tie, off_site）。依計畫的順序判斷，第一條成立就停。"""
    if card.programme_site:
        return "programme", False  # 規則 1、2、5
    return "unclear", False
