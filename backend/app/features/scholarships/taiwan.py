"""台灣學生能不能申請（issue #174）：網站先給台灣學生用，確定不能申請的不顯示給訪客。"""

from typing import Any

from app.features.matching.checks import nationality_check


def closed_to_taiwan(scope: str, codes: list[str], manual: dict[str, Any] | None) -> bool:
    """官網的國籍名單明確排除台灣，或有人工標記；沒寫、或不知道名單有哪些國家的不算，不猜。

    manual 是 extracted["manual"]：not_for_taiwan 標記國籍名單看不出來的，例如只給英國本地學費身分。
    """
    marked = ((manual or {}).get("not_for_taiwan") or {}).get("value") is True
    return marked or nationality_check("TW", scope, codes) == "fail"
