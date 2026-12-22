"""follow_ups 加 due_at（截止日期）

度量页改成看板式任务统计后要数「未来 1 天内到期」和「已逾期」，
这两个数没有截止日期就没法算。列可空：老工单不硬编日期。

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "follow_ups",
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("follow_ups", "due_at")
