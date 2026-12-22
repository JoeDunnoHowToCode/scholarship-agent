"""刪除 scholarships.name_zh：獎學金只用原名稱（issue #141、ADR-164）。

Revision ID: 7c1a9e4d2b60
Revises: 4945d522b49a
Create Date: 2026-12-22 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '7c1a9e4d2b60'
down_revision: str | Sequence[str] | None = '4945d522b49a'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """刪除中文名稱欄位；舊資料隨欄位刪除不可還原（使用者選 C）。"""
    op.drop_column('scholarships', 'name_zh')


def downgrade() -> None:
    """加回可為空的中文名稱欄位；已刪除的舊資料不會回來。"""
    op.add_column('scholarships', sa.Column('name_zh', sa.Text(), nullable=True))
