"""記錄搜不到的字（issue #118）：同一個字只留一列，再搜一次就把次數加 1。"""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.features.search_misses.models import MAX_WORDS, QUERY_MAX_LENGTH, SearchMiss


def normalize(query: str) -> str:
    """去掉前後空白、連續空白縮成一個、英文轉小寫，最長 100 字。
    例：「  Iceland   Design 」→「iceland design」。"""
    return " ".join(query.split()).lower()[:QUERY_MAX_LENGTH]


def record_miss(session: Session, query: str) -> None:
    """upsert：沒有這個字就新增一列（次數 1），已經有就次數加 1、更新最後一次搜的時間。
    用資料庫的 ON CONFLICT 一次做完，兩個人同時搜同一個字也不會多出兩列。"""
    query = normalize(query)
    if not query:
        return  # 只有空白的搜尋字不記
    now = datetime.now(UTC)
    statement = insert(SearchMiss).values(query=query, count=1, first_seen_at=now, last_seen_at=now)
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[SearchMiss.query],
            set_={"count": SearchMiss.count + 1, "last_seen_at": now},
        )
    )
    drop_oldest(session)
    session.commit()


def drop_oldest(session: Session) -> None:
    """防灌爆：依最後一次搜的時間由新到舊，第 1,001 個以後的全部刪掉。"""
    beyond_limit = select(SearchMiss.id).order_by(SearchMiss.last_seen_at.desc(), SearchMiss.id.desc()).offset(MAX_WORDS)
    session.execute(delete(SearchMiss).where(SearchMiss.id.in_(beyond_limit)))


def merge_miss(session: Session, other: SearchMiss) -> None:
    """把雲端記的一個字併進本機（issue #178）：次數相加，時間取最早與最晚。
    最後一次搜的時間一模一樣，代表這一批已經併過（上次還沒清掉雲端就斷線），不再加。呼叫的人負責 commit。"""
    statement = insert(SearchMiss).values(
        query=other.query, count=other.count, first_seen_at=other.first_seen_at, last_seen_at=other.last_seen_at
    )
    new = statement.excluded
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[SearchMiss.query],
            set_={
                "count": SearchMiss.count + new["count"],
                "first_seen_at": func.least(SearchMiss.first_seen_at, new.first_seen_at),
                "last_seen_at": func.greatest(SearchMiss.last_seen_at, new.last_seen_at),
            },
            where=SearchMiss.last_seen_at != new.last_seen_at,
        )
    )
