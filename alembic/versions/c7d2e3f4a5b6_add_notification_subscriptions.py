"""add notification_subscriptions table (人 × 事件类型)

Revision ID: c7d2e3f4a5b6
Revises: b5c8d1f2a7e4
Create Date: 2026-12-19 02:10:00.000000

改动：
新建 notification_subscriptions 表——一个人对一种事件类型的通知订阅。

为什么需要：docs/01 §2.7 说「事件 → 接收人映射可配置」，但之前那只是
services/notify.py 里的 DEFAULT_ROUTES 常量（硬编码在代码里）。用户改不了、
也看不见自己会被通知什么。需求要「通知订阅与发送记录」，所以把订阅落到库里。

粒度：**人 × 事件类型**（同一个人对同一事件类型只留一行）。

软删：退订 = deleted_at 非空，不是删行。保留历史 + 让界面能显示
「曾订阅过、后来取消了」。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "c7d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "b5c8d1f2a7e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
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
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_notification_subscriptions_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "event_type", name="uq_notification_subscription"
        ),
    )
    op.create_index(
        "ix_notification_subscription_user",
        "notification_subscriptions",
        ["user_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_notification_subscription_user", table_name="notification_subscriptions"
    )
    op.drop_table("notification_subscriptions")
