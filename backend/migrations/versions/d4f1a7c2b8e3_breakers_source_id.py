"""breakers source_id

Revision ID: d4f1a7c2b8e3
Revises: c3a9d58e2f41
Create Date: 2026-11-29 11:20:00

ADR-141：斷路器記下是哪個來源花太多而打開的（只有單一來源超過上限時才記），
那個來源停用後，新的一輪開始前自動關回。來源刪掉時設成空白。
手寫：背景程式照磁碟上的程式開工作，先加欄位、再改資料表類別。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd4f1a7c2b8e3'
down_revision: str | Sequence[str] | None = 'c3a9d58e2f41'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('breakers', sa.Column('source_id', sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        'breakers_source_id_fkey', 'breakers', 'sources', ['source_id'], ['id'], ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('breakers_source_id_fkey', 'breakers', type_='foreignkey')
    op.drop_column('breakers', 'source_id')
