"""扩展模型：保存视图 + 登录会话（与核心 13 表分开，见 models.py）。

拆出来的原因：models.py 已经接近 500 行上限，这两张是 v2 后加的辅助表
（saved_views / user_sessions），不属于 docs/01 第 3 节的核心 13 张表。

注意：必须在 pmtool.models 之后 import，才能拿到同一个 Base；
`from pmtool.models import SavedView, UserSession` 仍然可用（models.py 末尾导入）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from pmtool.models import Base, _uuid


# ---------------------------------------------------------------------------
# saved_view（保存视图：筛选/分组/排序的命名快照）
# ---------------------------------------------------------------------------
class SavedView(Base):
    __tablename__ = "saved_views"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # 视图类型：follow_up / project / metric
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    # 查询条件（筛选 / 分组 / 排序 / 列），JSONB 保持可扩展
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # 是否共享给同项目成员（默认私有）
    shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_saved_view_owner_name"),
        CheckConstraint(
            "scope IN ('follow_up','project','metric')", name="ck_saved_view_scope"
        ),
        Index("ix_saved_view_owner", "owner_id"),
    )


# ---------------------------------------------------------------------------
# session（登录会话：登录成功后签发的本系统自己的 token）
# ---------------------------------------------------------------------------
class UserSession(Base):
    """登录会话。飞书 OAuth 回调成功后签发，前端/客户端凭此鉴权。

    不持有飞书 token（不申请 offline_access），只是本系统自己的会话凭证。
    """

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # 会话 token = 随机串（cookie 或 Authorization: Bearer 都可携带）
    token: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_user_session_token", "token"),
        Index("ix_user_session_user", "user_id"),
    )


# ---------------------------------------------------------------------------
# notification_subscription（通知订阅：人 × 事件类型）
# ---------------------------------------------------------------------------
class NotificationSubscription(Base):
    """一个人对一种事件类型的订阅。

    为什么要有这张表：docs/01 §2.7 写「事件 → 接收人映射可配置」，
    但之前那只是 services/notify.py 里的 DEFAULT_ROUTES 常量（代码里的
    硬编码），用户改不了、也看不见。需求要「通知可订阅、发送记录可查」，
    所以把订阅落到库里，粒度是**人 × 事件类型**。

    语义：**显式订阅优先**。
    - 用户显式订阅了某事件 → 收到（无论默认路由是否包含他）
    - 用户显式退订了某事件 → 不收（即使默认路由包含他）
    - 用户对某事件没有任何记录 → 走默认路由（角色广播）

    「退订」用一行 deleted_at 非空表示（软删），保留历史，
    并让「订阅记录」界面能显示「你曾订阅过、后来取消了」。
    """

    __tablename__ = "notification_subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # 非空 = 已退订（软删）；空 = 订阅中
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        # 同一个人对同一事件类型只留一行（退订 = 改 deleted_at）
        UniqueConstraint("user_id", "event_type", name="uq_notification_subscription"),
        Index("ix_notification_subscription_user", "user_id"),
    )


__all__ = ["SavedView", "UserSession", "NotificationSubscription"]
