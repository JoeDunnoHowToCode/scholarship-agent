"""search_misses 資料表（issue #118）：訪客搜不到結果的搜尋字與次數。

只存搜尋字本身（正規化過），不存 IP、User-Agent、使用者 id 等任何能認出是誰的資料。
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base

# 搜尋字最長幾個字，超過就截斷（正規化規則見 service.normalize）
QUERY_MAX_LENGTH = 100
# 最多留幾個不同的字；超過就刪 last_seen_at 最舊的，避免有人亂打字把表灌爆
MAX_WORDS = 1000


class SearchMiss(Base):
    """一個搜不到的字一列；同一個字再搜一次就把 count 加 1。"""

    __tablename__ = "search_misses"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    query: Mapped[str] = mapped_column(String(QUERY_MAX_LENGTH), unique=True, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # 超過 1,000 個字時，刪掉這欄最舊的（防灌爆）；加索引讓排序刪除不用掃整張表
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
