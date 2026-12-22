"""人员管理服务：建号、改角色/团队、停用启用、改密码。

对应原始需求第 1 条隐含的前置条件，「研发谁接手」要能落到**真实的人**，
人就必须能被维护。之前 users 只有只读接口（给下拉框填 id/name/role），
建号只能跑 SQL 脚本，界面上完全无法维护。

权限（矩阵 1.1 的延伸，写在 docs/01 §2.9 之后）：
- 建号 / 改角色 / 停用 / 设管理员：管理员（role='lead' 或 users.is_admin，
  任何角色成员都可以被设为管理员 —— 见 permissions.is_admin）
- PM：可以建号与改**自己团队的**普通成员吗？**不能**。
  矩阵里 PM 的权限范围是「自己管的项目」，人员管理是全局台账，
  混进来会让 PM 能给自己升权（把自己改成 lead）。所以只有 lead 能管人。
- 改自己的密码：任何登录用户（本人）
- lead 可以重置别人的密码

**为什么 PM 不能建号**：角色是权限的根。PM 若能建号并指定 role='lead'，
就等于自己给自己提权，矩阵形同虚设。所以人员管理是 lead 单点职责。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import User
from pmtool.services import audit as audit_svc
from pmtool.services import passwords as pwd
from pmtool.services import permissions as perm

VALID_ROLES = ("dev", "pm", "qa", "lead")


class UserManagementError(Exception):
    """人员管理操作错误（API 层转 400）。"""


class UserNotFound(UserManagementError):
    """用户不存在（API 层转 404）。"""


@dataclass(frozen=True)
class UserResult:
    id: str
    name: str
    username: str | None
    role: str
    team: str | None
    active: bool
    is_admin: bool = False
    feishu_open_id: str | None = None


def _to_result(u: User) -> UserResult:
    return UserResult(
        id=u.id,
        name=u.name,
        username=u.username,
        role=u.role,
        team=u.team,
        active=u.active,
        is_admin=bool(u.is_admin),
        feishu_open_id=u.feishu_open_id,
    )


# ---------------------------------------------------------------------------
# 权限：只有 lead 能管理人员
# ---------------------------------------------------------------------------
def assert_can_manage_users(actor: User) -> None:
    """人员管理是全局台账，只有管理员能做。

    管理员 = role='lead' 或 is_admin=True（任何角色都可以被设为管理员）。
    PM 不会被默认放进来：他只是流程里的角色，不是管理员。
    """
    if not perm.is_admin(actor):
        raise perm.PermissionDenied(
            f"只有管理员能管理人员，你当前是{perm.role_name(actor.role)}"
        )


# ---------------------------------------------------------------------------
# 设 / 取消管理员（任何角色成员都可以被设为管理员）
# ---------------------------------------------------------------------------
def set_admin(
    session: Session, actor: User, user_id: str, is_admin: bool
) -> UserResult:
    """设置或取消某个成员的管理员标记。只有管理员能操作。

    为什么不能取消自己：管理员入口是人员管理与空间管理，最后一个管理员
    把自己取消掉，此后没人能再把人设回管理员（只能改库）。
    """
    assert_can_manage_users(actor)

    u = session.get(User, user_id)
    if u is None:
        raise UserNotFound(f"用户不存在: {user_id}")
    if bool(u.is_admin) == bool(is_admin):
        return _to_result(u)
    if not is_admin:
        if u.id == actor.id:
            raise UserManagementError("不能取消自己的管理员（会锁死管理员入口）")
        # lead 去掉标记后仍然按管理员对待（role 兜底），只有非 lead 才可能失去管理员身份
        if u.role != "lead" and not _has_other_active_admin(session, u.id):
            raise UserManagementError("系统至少要保留一个启用的管理员")

    old = bool(u.is_admin)
    u.is_admin = bool(is_admin)
    session.flush()
    audit_svc.record_changes(session, "user", u.id, {"is_admin": (old, u.is_admin)}, actor.id)
    return _to_result(u)


# ---------------------------------------------------------------------------
# 建号
# ---------------------------------------------------------------------------
def create_user(
    session: Session,
    actor: User,
    name: str,
    role: str,
    username: str,
    password: str,
    team: str | None = None,
    feishu_open_id: str | None = None,
) -> UserResult:
    """建号。只有 lead。"""
    assert_can_manage_users(actor)

    name = (name or "").strip()
    username = (username or "").strip()
    if not name:
        raise UserManagementError("姓名不能为空")
    if len(name) > 64:
        raise UserManagementError(f"姓名过长（{len(name)} 字，上限 64）")
    if role not in VALID_ROLES:
        raise UserManagementError(f"角色只能是 {'/'.join(VALID_ROLES)}，收到的是 {role}")
    if not username:
        raise UserManagementError("账号不能为空")
    if len(username) > 64:
        raise UserManagementError(f"账号过长（{len(username)} 字，上限 64）")
    if not password:
        raise UserManagementError("密码不能为空")
    if len(password) < 6:
        raise UserManagementError("密码至少 6 位")
    if len(password) > 128:
        raise UserManagementError("密码过长（上限 128）")

    exists = session.execute(
        select(User).where(User.username == username)
    ).scalar_one_or_none()
    if exists is not None:
        raise UserManagementError(f"账号已存在: {username}")

    feishu_open_id = (feishu_open_id or "").strip() or None
    if feishu_open_id:
        dup = session.execute(
            select(User).where(User.feishu_open_id == feishu_open_id)
        ).scalar_one_or_none()
        if dup is not None:
            raise UserManagementError(f"飞书 open_id 已被占用: {feishu_open_id}")

    u = User(
        name=name,
        role=role,
        username=username,
        password_hash=pwd.hash_password(password),
        team=(team or None),
        feishu_open_id=(feishu_open_id or None),
    )
    session.add(u)
    session.flush()

    audit_svc.record_changes(
        session,
        "user",
        u.id,
        {
            "name": (None, u.name),
            "username": (None, u.username),
            "role": (None, u.role),
            "team": (None, u.team),
            "feishu_open_id": (None, u.feishu_open_id),
        },
        actor.id,
    )
    return _to_result(u)


# ---------------------------------------------------------------------------
# 改角色 / 团队 / 姓名
# ---------------------------------------------------------------------------
def update_user(
    session: Session,
    actor: User,
    user_id: str,
    name: str | None = None,
    role: str | None = None,
    team: str | None = None,
    feishu_open_id: str | None = None,
) -> UserResult:
    """改成员信息。只有 lead。

    feishu_open_id 的三种取值：None = 本次不改；"" = 解绑（清空）；
    非空字符串 = 绑定到该 open_id（查重，不能占用别人已绑的）。
    """
    assert_can_manage_users(actor)

    u = session.get(User, user_id)
    if u is None:
        raise UserNotFound(f"用户不存在: {user_id}")

    changes: dict[str, tuple] = {}

    if name is not None:
        new_name = name.strip()
        if not new_name:
            raise UserManagementError("姓名不能为空")
        if len(new_name) > 64:
            raise UserManagementError(f"姓名过长（{len(new_name)} 字，上限 64）")
        if new_name != u.name:
            changes["name"] = (u.name, new_name)
            u.name = new_name

    if role is not None:
        if role not in VALID_ROLES:
            raise UserManagementError(f"角色只能是 {'/'.join(VALID_ROLES)}，收到的是 {role}")
        if role != u.role:
            # 降级 lead 时要确认「除了他之外还有别的启用管理员」（lead 或 is_admin），
            # 否则系统会失去最后一个管理员
            if u.role == "lead" and not _has_other_active_admin(session, u.id):
                raise UserManagementError("系统至少要保留一个启用的管理员")
            changes["role"] = (u.role, role)
            u.role = role

    if team is not None:
        new_team = team.strip() or None
        if new_team != u.team:
            changes["team"] = (u.team, new_team)
            u.team = new_team

    if feishu_open_id is not None:
        # 空串 = 解绑（清空）；None = 本次不改（不会进这个分支）
        new_open_id = feishu_open_id.strip() or None
        if new_open_id != u.feishu_open_id:
            if new_open_id is not None:
                dup = session.execute(
                    select(User).where(
                        User.feishu_open_id == new_open_id, User.id != u.id
                    )
                ).scalar_one_or_none()
                if dup is not None:
                    raise UserManagementError(f"飞书 open_id 已被占用: {new_open_id}")
            changes["feishu_open_id"] = (u.feishu_open_id, new_open_id)
            u.feishu_open_id = new_open_id

    if changes:
        session.flush()
        audit_svc.record_changes(session, "user", u.id, changes, actor.id)
    return _to_result(u)


# ---------------------------------------------------------------------------
# 停用 / 启用
# ---------------------------------------------------------------------------
def set_active(session: Session, actor: User, user_id: str, active: bool) -> UserResult:
    """停用或启用成员。只有 lead。

    停用 = 吊销其所有会话（否则已登录的会话还能继续用）+ 标记不可登录。
    """
    assert_can_manage_users(actor)

    u = session.get(User, user_id)
    if u is None:
        raise UserNotFound(f"用户不存在: {user_id}")
    if u.id == actor.id and not active:
        raise UserManagementError("不能停用自己（会锁死管理员入口）")
    if not active and perm.is_admin(u) and not _has_other_active_admin(session, u.id):
        raise UserManagementError("系统至少要保留一个启用的管理员")
    if u.active == active:
        return _to_result(u)

    u.active = active
    if not active:
        _revoke_sessions(session, u.id)
    session.flush()
    audit_svc.record_changes(
        session, "user", u.id, {"active": (not active, active)}, actor.id
    )
    return _to_result(u)


def _has_other_active_admin(session: Session, exclude_id: str) -> bool:
    """除 exclude_id 之外是否还有别的启用管理员（lead 或 is_admin）。"""
    from sqlalchemy import or_

    rows = session.execute(
        select(User).where(
            or_(User.role == "lead", User.is_admin.is_(True)),
            User.active.is_(True),
            User.id != exclude_id,
        )
    ).scalars().all()
    return len(rows) > 0


def _revoke_sessions(session: Session, user_id: str) -> None:
    """吊销某用户的全部会话（停用 / 改密码后立即生效）。"""
    from pmtool.models import UserSession

    rows = session.execute(
        select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.revoked_at = now


# ---------------------------------------------------------------------------
# 改密码
# ---------------------------------------------------------------------------
def change_password(
    session: Session,
    actor: User,
    user_id: str,
    new_password: str,
    old_password: str | None = None,
) -> None:
    """改密码。

    - 本人改自己的密码：必须给对旧密码（防会话被劫持后直接改密码）
    - lead 重置别人的密码：不需要旧密码，但会吊销对方全部会话
    """
    if not new_password:
        raise UserManagementError("新密码不能为空")
    if len(new_password) < 6:
        raise UserManagementError("密码至少 6 位")
    if len(new_password) > 128:
        raise UserManagementError("密码过长（上限 128）")

    u = session.get(User, user_id)
    if u is None:
        raise UserNotFound(f"用户不存在: {user_id}")

    is_self = u.id == actor.id
    if not is_self:
        assert_can_manage_users(actor)
    elif old_password is None:
        raise UserManagementError("修改自己的密码需要提供旧密码")
    elif not pwd.verify_password(old_password, u.password_hash):
        raise UserManagementError("旧密码不正确")

    u.password_hash = pwd.hash_password(new_password)
    _revoke_sessions(session, u.id)
    session.flush()
    audit_svc.record_changes(
        session, "user", u.id, {"password_hash": (None, "***")}, actor.id
    )


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------
def list_users(session: Session, include_inactive: bool = False) -> list[UserResult]:
    """人员列表。lead 能看全部（含停用），其他人只能看启用的。"""
    stmt = select(User)
    if not include_inactive:
        stmt = stmt.where(User.active.is_(True))
    rows = session.execute(stmt.order_by(User.role, User.name)).scalars().all()
    return [_to_result(u) for u in rows]


__all__ = [
    "UserManagementError",
    "UserNotFound",
    "UserResult",
    "VALID_ROLES",
    "assert_can_manage_users",
    "create_user",
    "update_user",
    "set_admin",
    "set_active",
    "change_password",
    "list_users",
]
