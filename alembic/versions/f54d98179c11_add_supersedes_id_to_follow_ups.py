"""add supersedes_id to follow_ups + 纠错链

Revision ID: f54d98179c11
Revises: 75ec283e47ca
Create Date: 2026-12-18 10:31:15.346138

改动：
1. follow_ups 加 supersedes_id（反向指针：纠错新行指向被取代的旧行，用于追溯链）
2. 重装不可变触发器：rejections.rejected_at 允许「纠错命令」在
   `pmtool.allow_ts_correction = on` 的同一事务里改，其余路径仍被拦
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from pmtool.immutability import IMMUTABLE_TIMESTAMP_SQL

# revision identifiers, used by Alembic.
revision: str = 'f54d98179c11'
down_revision: Union[str, Sequence[str], None] = '75ec283e47ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "follow_ups",
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
    )
    op.create_index(
        "ix_follow_ups_supersedes", "follow_ups", ["supersedes_id"], unique=False
    )
    # 触发器函数体变了（加了纠错开关），必须重装
    op.execute(IMMUTABLE_TIMESTAMP_SQL)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_follow_ups_supersedes", table_name="follow_ups")
    op.drop_column("follow_ups", "supersedes_id")
