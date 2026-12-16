"""建立 users 資料表並將 identity sequence 起始值設為 2（ADR-154）。

Revision ID: f3a8d2c1b9e4
Revises: e7b2c4d9a1f0
Create Date: 2026-12-15 10:05:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3a8d2c1b9e4"
down_revision: str | Sequence[str] | None = "e7b2c4d9a1f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """建立極簡 users 表；保留 id = 1 給擁有者首次白名單登入，不寫入佔位 Email。"""
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(start=2), nullable=False),
        sa.Column("google_sub", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("google_sub"),
    )


def downgrade() -> None:
    """移除 users 表。"""
    op.drop_table("users")
