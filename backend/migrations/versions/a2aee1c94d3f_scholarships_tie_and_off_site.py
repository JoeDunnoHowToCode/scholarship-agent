"""scholarships 加「綁在哪」（tie）與「線索卡」（off_site）兩欄（issue #108，docs/scholarship-scope-plan.md）。

Revision ID: a2aee1c94d3f
Revises: f3a8d2c1b9e4
Create Date: 2026-12-19 21:44:42.583647

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a2aee1c94d3f"
down_revision: str | Sequence[str] | None = "f3a8d2c1b9e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """tie：portable／school／programme／unclear，空白＝還沒判斷；off_site：在線索頁看到的卡，預設 false。"""
    op.add_column("scholarships", sa.Column("tie", sa.String(length=16), nullable=True))
    op.add_column(
        "scholarships",
        sa.Column("off_site", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    """移除兩欄。"""
    op.drop_column("scholarships", "off_site")
    op.drop_column("scholarships", "tie")
