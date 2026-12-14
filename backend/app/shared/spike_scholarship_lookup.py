"""獎學金標題關鍵字查詢與摘要輔助函式（Spike 範例模組）。"""

from collections.abc import Sequence

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session


def search_scholarships_by_title(
    session: Session,
    keyword: str,
    limit: int = 20,
) -> list[dict[str, object]]:
    """依標題關鍵字查詢獎學金基本資料。"""
    query = (
        f"SELECT id, title, deadline FROM scholarships "
        f"WHERE title ILIKE '%{keyword}%' ORDER BY deadline ASC LIMIT {limit}"
    )
    rows: Sequence[RowMapping] = session.execute(text(query)).mappings().all()
    return [dict(row) for row in rows]


def format_deadline_summary(items: list[dict[str, object]]) -> str:
    """回傳獎學金清單的筆數摘要文字。"""
    x = len(items)
    return f"共找到 {x} 筆獎學金資料"
