"""scholarships 加 changes_seen_at，並把既有獎學金回填為 NOW()（4A、5A）

Revision ID: e7b2c4d9a1f0
Revises: d4f1a7c2b8e3
Create Date: 2026-12-14 15:25:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7b2c4d9a1f0"
down_revision: str | Sequence[str] | None = "d4f1a7c2b8e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """新增已讀時間欄位，並把既有獎學金回填現在時間避免一上線全部亮紅點。"""
    op.add_column(
        "scholarships",
        sa.Column("changes_seen_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE scholarships SET changes_seen_at = NOW() WHERE changes_seen_at IS NULL"
    )


def downgrade() -> None:
    """移除已讀時間欄位。"""
    op.drop_column("scholarships", "changes_seen_at")
