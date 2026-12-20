"""搜不到排行的 API（issue #118）：管理員在紀錄頁看訪客最常搜卻搜不到的字。"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.auth.deps import require_admin
from app.features.search_misses.models import SearchMiss
from app.shared.db import get_session

DbSession = Annotated[Session, Depends(get_session)]

# 工作台 API：沒登入 401、不是管理員 403（ADR-154）
router = APIRouter(prefix="/api/search-misses", tags=["紀錄"], dependencies=[Depends(require_admin)])

# 排行列幾個字
TOP = 50


class SearchMissOut(BaseModel):
    query: str
    count: int
    last_seen_at: datetime


@router.get("")
def list_search_misses(session: DbSession) -> list[SearchMissOut]:
    """次數最多的前 50 個字；次數一樣時，最近被搜的排前面。"""
    rows = session.scalars(
        select(SearchMiss).order_by(SearchMiss.count.desc(), SearchMiss.last_seen_at.desc()).limit(TOP)
    )
    return [SearchMissOut(query=r.query, count=r.count, last_seen_at=r.last_seen_at) for r in rows]
