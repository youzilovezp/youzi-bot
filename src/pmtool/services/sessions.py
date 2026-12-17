"""登录会话：飞书 OAuth 成功后签发本系统自己的 token。

设计（docs/01-solution-v2.md 2.9）：
- 登录成功必须**签发本系统自己的 session/JWT**，不是只返回用户 JSON
- 不持有飞书 token（不申请 offline_access），只保存本系统自己的会话凭证
- 会话凭证同时支持两种携带方式：Cookie（`pmtool_session`）与
  `Authorization: Bearer <token>`；本地验证仍可用 `X-User-Id` 头

为什么要有会话：
- `X-User-Id` 是可伪造的；真实登录必须有一个服务端可校验、可吊销的凭证
- 会话有有效期与吊销时间（离职/停用可立即失效）
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import User, UserSession

# 会话有效期（默认 12 小时，可用环境变量覆盖；不硬编码在调用方）
DEFAULT_TTL_HOURS = 12
COOKIE_NAME = "pmtool_session"


def _ttl() -> timedelta:
    import os

    return timedelta(hours=int(os.environ.get("SESSION_TTL_HOURS", DEFAULT_TTL_HOURS)))


def issue(session: Session, user: User) -> UserSession:
    """登录成功：签发一条新的会话记录。"""
    now = datetime.now(timezone.utc)
    row = UserSession(
        token=secrets.token_urlsafe(32),
        user_id=user.id,
        created_at=now,
        expires_at=now + _ttl(),
    )
    session.add(row)
    session.flush()
    return row


def resolve(session: Session, token: str | None) -> User | None:
    """凭 token 找用户。已过期 / 已吊销 / 用户停用 都返回 None。"""
    if not token:
        return None
    row = session.execute(
        select(UserSession).where(UserSession.token == token)
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.revoked_at is not None:
        return None
    expires = row.expires_at
    if expires.tzinfo is None:  # 兼容无时区存储
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        return None
    user = session.get(User, row.user_id)
    if user is None or not user.active:
        return None
    return user


def revoke(session: Session, token: str) -> bool:
    """吊销会话（登出 / 停用）。"""
    row = session.execute(
        select(UserSession).where(UserSession.token == token)
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        return False
    row.revoked_at = datetime.now(timezone.utc)
    return True


__all__ = ["issue", "resolve", "revoke", "COOKIE_NAME"]
