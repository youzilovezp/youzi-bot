"""项目级成员与角色：权限随项目走。

为什么需要这张表（2026-12-24）：
    全局角色只说「你是谁」（研发/测试/产品/管理员），
    项目级角色说「**在这个项目里**你是什么身份」。
    同一个人在 A 项目是主责研发、在 B 项目是验收人 —— 只有全局角色表达不了，
    权限就只能全局一刀切，换个项目就得换个人。这在小团队里不成立。

规则：
- 建项目时按各人的全局角色自动初始化（每个人带自己的角色进项目）。
- 管理员之后可以在项目里单独调某人的角色，或把人加进/移出项目。
- 被指派为研发的人自动获得该项目的「研发」身份（否则提交验收会被门禁拦掉）。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, Project, ProjectMember, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm


class ProjectMemberError(Exception):
    """项目成员操作错误（API 层转 400）。"""


@dataclass(frozen=True)
class MemberResult:
    id: str
    project_id: str
    user_id: str
    role: str


def init_project_members(
    session: Session,
    project_id: str,
    owner_id: str | None = None,
    creator_id: str | None = None,
) -> int:
    """建项目时初始化成员：负责人 + 建项目的人，各带自己的全局角色进项目。

    返回新建的成员数。

    为什么**只**加这两个人，不是所有启用用户：
        project_members 的意义是「谁在这个项目里、他是什么身份」。
        如果把所有人加进去，这张表就退化成一张全局名单，
        「是不是这个项目的人」这个判断彻底失效 ——
        而权限随项目走正是靠它判断的（assert_can_maintain 看成员表）。
        所以只有真正在这个项目里的人才是成员：
            - 负责人（projects.pm_id）：他负责这个项目；
            - 建项目的人：他发起的；
            - 被指派的研发：assign_dev 时自动补上（见 sync_assignment）；
            - 管理员想加别人时：在项目成员里显式添加。
        空间成员建卡片靠的是另一条规则（can_create_card 里的空间成员分支），
        不需要进成员表。
    """
    existing = {
        uid
        for (uid,) in session.execute(
            select(ProjectMember.user_id).where(ProjectMember.project_id == project_id)
        ).all()
    }
    count = 0
    for uid in (owner_id, creator_id):
        if not uid or uid in existing:
            continue
        u = session.get(User, uid)
        if u is None or not u.active:
            continue
        session.add(
            ProjectMember(
                id=_new_id(),
                project_id=project_id,
                user_id=u.id,
                role=u.role,
            )
        )
        existing.add(u.id)
        count += 1
    session.flush()
    return count


def ensure_member(
    session: Session, project_id: str, user_id: str, role: str | None = None
) -> ProjectMember:
    """把某人加进项目；已在项目里就返回现有记录。"""
    if role is not None and role not in perm.ROLES:
        raise ProjectMemberError(
            f"角色只能是 {'/'.join(perm.ROLES)}，收到的是 {role}"
        )
    row = session.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    if row is not None:
        return row[0]
    u = session.get(User, user_id)
    if u is None:
        raise ProjectMemberError(f"成员不存在: {user_id}")
    if not u.active:
        raise ProjectMemberError(f"「{u.name}」已停用，不能加进项目")
    m = ProjectMember(
        id=_new_id(),
        project_id=project_id,
        user_id=user_id,
        role=role or u.role,
    )
    session.add(m)
    session.flush()
    return m


def set_member_role(
    session: Session, actor: User, project_id: str, user_id: str, role: str
) -> MemberResult:
    """改某人在项目里的角色。"""
    if role not in perm.ROLES:
        raise ProjectMemberError(
            f"角色只能是 {'/'.join(perm.ROLES)}，收到的是 {role}"
        )
    row = session.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    if row is None:
        raise ProjectMemberError("这个人还不在这个项目里")
    m = row[0]
    old = m.role
    if old == role:
        return MemberResult(id=m.id, project_id=project_id, user_id=user_id, role=role)
    m.role = role
    session.flush()
    audit_svc.record_changes(
        session, "project_member", m.id, {"role": (old, role)}, actor.id
    )
    return MemberResult(id=m.id, project_id=project_id, user_id=user_id, role=role)


def remove_member(
    session: Session, actor: User, project_id: str, user_id: str
) -> None:
    """把人移出项目。"""
    row = session.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    if row is None:
        raise ProjectMemberError("这个人还不在这个项目里")
    m = row[0]
    session.delete(m)
    session.flush()
    audit_svc.record_changes(
        session, "project_member", m.id, {"removed": (m.user_id, None)}, actor.id
    )


def list_members(session: Session, project_id: str) -> list[dict]:
    """项目成员列表（含姓名与角色）。"""
    rows = session.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.created_at, User.name)
    ).all()
    return [
        {
            "id": m.id,
            "user_id": u.id,
            "name": u.name,
            "username": u.username,
            "role": m.role,
            "role_name": perm.role_name(m.role),
            # 全局角色：项目级角色是**在这个项目里**的身份，
            # 全局角色是「他本来是谁」。两个都显示出来，
            # 管理员才能看出「这个人在这个项目里换了个身份」。
            "global_role": u.role,
            "global_role_name": perm.role_name(u.role),
            "is_admin": bool(u.is_admin),
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m, u in rows
    ]


def sync_assignment(
    session: Session, project_id: str, dev_id: str
) -> None:
    """被指派为研发的人，自动获得该项目的「研发」身份。

    没有这一步，被指派的人在项目里就没有身份，提交验收会被门禁拦掉 ——
    指派是「他在这个项目里干活」的事实，成员表必须跟上。
    """
    ensure_member(session, project_id, dev_id, role=None)


def _new_id() -> str:
    import uuid

    return str(uuid.uuid4())


__all__ = [
    "ProjectMemberError",
    "MemberResult",
    "init_project_members",
    "ensure_member",
    "set_member_role",
    "remove_member",
    "list_members",
    "sync_assignment",
]
