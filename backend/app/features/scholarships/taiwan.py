"""台灣學生能不能申請（issue #174）：網站先給台灣學生用，確定不能申請的不顯示給訪客。"""

from app.features.matching.checks import nationality_check


def closed_to_taiwan(scope: str, codes: list[str]) -> bool:
    """官網的國籍名單明確排除台灣才算；沒寫、或不知道名單有哪些國家的不算，不猜。"""
    return nationality_check("TW", scope, codes) == "fail"
