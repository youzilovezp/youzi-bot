"""删掉 notification_subscriptions：通知只在指派时发给被指派的人

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-23 10:00:00.000000

产品口径改了：只保留「指派时私聊被指派的人」两类通知（dev.assigned /
follow_up.assigned），那张「人 × 事件类型 × 三态」的订阅矩阵没必要，
订阅表一起删。发送记录（notification_outbox）保留，用于排查私聊失败。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_notification_subscription_user", table_name="notification_subscriptions")
    op.drop_table("notification_subscriptions")


def downgrade() -> None:
    op.create_table(
        "notification_subscriptions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_notification_subscriptions_user", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "event_type", name="uq_notification_subscription"),
    )
    op.create_index(
        "ix_notification_subscription_user", "notification_subscriptions", ["user_id"]
    )
