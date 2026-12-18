"""账号密码登录（认证）。

与飞书 OAuth 并存但独立：飞书 OAuth 需要飞书应用凭据，本机与内网部署
常常没有；账号密码是兜底也是默认入口。

要点：
- 用户名唯一；`users.username` 为空的用户只能用飞书 OAuth 登录；
- 密码错误与用户不存在返回**同样的**提示（不泄露账号是否存在）；
- 登录成功签发本系统自己的 session（复用 services/sessions.py），
  不持有任何第三方 token；
- 停用用户（active=false）不能登录。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import User
from pmtool.services import passwords as pwd
from pmtool.services import sessions as sessions_svc


class LoginError(Exception):
    """登录失败（用户名不存在 / 密码不对 / 已停用）。"""


def find_by_username(session: Session, username: str) -> User | None:
    if not username:
        return None
    return session.execute(
        select(User).where(User.username == username)
    ).scalar_one_or_none()


def authenticate(session: Session, username: str, password: str) -> User:
    """校验账号密码，抛 LoginError 表示失败。

    失败时不区分「账号不存在」和「密码不对」——两者耗时也要接近，
    否则能靠响应时间枚举出有效账号。
    """
    user = find_by_username(session, username)
    if user is None:
        # 对不存在的账号也算一次哈希，让两条路径耗时接近
        pwd.verify_password(password, pwd.hash_password("dummy"))
        raise LoginError("账号或密码不正确")
    if not user.active:
        raise LoginError("账号已停用")
    if not pwd.verify_password(password, user.password_hash):
        raise LoginError("账号或密码不正确")
    return user


def login(session: Session, username: str, password: str) -> sessions_svc.UserSession:
    """账号密码登录成功：签发会话。调用方负责 session.commit()。"""
    user = authenticate(session, username, password)
    sess = sessions_svc.issue(session, user)
    # 哈希强度落后时顺手升级（平滑迁移，不需要用户改密码）
    if pwd.needs_rehash(user.password_hash):
        user.password_hash = pwd.hash_password(password)
    return sess


__all__ = ["LoginError", "authenticate", "find_by_username", "login"]
