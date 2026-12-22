"""扩展模型：保存视图 + 登录会话（与核心 13 表分开，见 models.py）。

拆出来的原因：models.py 已经接近 500 行上限，这两张是 v2 后加的辅助表
（saved_views / user_sessions），不属于 docs/01 第 3 节的核心 13 张表。

2026-12：通知订阅表 notification_subscriptions 已删（通知只在指派时发给
被指派的人，不需要订阅矩阵），见 alembic b2c3d4e5f6a7。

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


__all__ = ["SavedView", "UserSession"]
