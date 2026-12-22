"""還沒分類的領域寫法 API（#134）：管理員在紀錄頁看對照表還認不得哪些寫法，再到 field_tags.py 補。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.features.auth.deps import require_admin
from app.features.scholarships.field_tags import count_writings, is_unmapped
from app.shared.db import get_session

DbSession = Annotated[Session, Depends(get_session)]

# 工作台 API：沒登入 401、不是管理員 403（ADR-154）
router = APIRouter(prefix="/api/field-tags", tags=["紀錄"], dependencies=[Depends(require_admin)])


class UnmappedWriting(BaseModel):
    writing: str  # AI 抽取的英文領域，轉成小寫
    count: int  # 出現在幾筆獎學金


@router.get("/unmapped")
def list_unmapped(session: DbSession) -> list[UnmappedWriting]:
    """對照表認不得的寫法，出現最多的在前。"""
    return [UnmappedWriting(writing=writing, count=count) for writing, count in count_writings(session) if is_unmapped(writing)]
