"""列表預設不列已封存的獎學金；archived=True 才列（docs/ui-review-2.md 待決定 3 乙、ADR-106）。

用管理員看：訪客看不到台灣學生不能申請的（issue #174），筆數會比較少。
真的資料庫，只讀：開發資料庫有 46 筆已封存；CI 的空資料庫沒有，那時只檢查預設不列。
"""

from sqlalchemy import func, select

from app.features.auth.deps import AuthUser
from app.features.scholarships import api
from app.features.scholarships.models import Scholarship, ScholarshipStatus
from app.shared.db import SessionLocal

OWNER = AuthUser(id=1, email="owner@example.com", role="admin")


def test_list_hides_archived_unless_asked() -> None:
    with SessionLocal() as session:
        archived = session.scalar(
            select(func.count()).where(
                Scholarship.status == ScholarshipStatus.ARCHIVED,
                Scholarship.duplicate_of.is_(None),
                Scholarship.source_id.is_not(None),
                Scholarship.off_site.is_(False),  # 線索卡不在列表裡（issue #127）
            )
        )
        default = api.list_scholarships(session, user=OWNER)
        assert all(row.status != "archived" for row in default.rows)
        shown = api.list_scholarships(session, archived=True, user=OWNER)
        assert sum(row.status == "archived" for row in shown.rows) == archived
        assert len(shown.rows) == len(default.rows) + archived
