"""follow_up_events 的 type 约束加「撤销」。

看板移动要可逆：拖错了要能退回上一个状态。撤销是一个独立事实，
要在工单时间线上看得见，所以扩 CHECK 约束而不是塞进「状态转移」。

revision id: d8e3f4a5b6c7
Revises: c7d2e3f4a5b6
Create Date: 2026-12-19
"""

from __future__ import annotations

from alembic import op

revision = "d8e3f4a5b6c7"
down_revision = "c7d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE follow_up_events DROP CONSTRAINT IF EXISTS ck_event_type"
    )
    op.execute(
        """
        ALTER TABLE follow_up_events
        ADD CONSTRAINT ck_event_type
        CHECK (type IN ('状态转移','复验不通过','重开','纠错','撤销'))
        """
    )


def downgrade() -> None:
    # 回退前先把「撤销」事件清掉——否则老约束会挡住
    op.execute("DELETE FROM follow_up_events WHERE type = '撤销'")
    op.execute(
        "ALTER TABLE follow_up_events DROP CONSTRAINT IF EXISTS ck_event_type"
    )
    op.execute(
        """
        ALTER TABLE follow_up_events
        ADD CONSTRAINT ck_event_type
        CHECK (type IN ('状态转移','复验不通过','重开','纠错'))
        """
    )
