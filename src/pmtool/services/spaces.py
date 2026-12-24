"""空间（板栗看板的「我的团队」）：看板分组 + 成员 + 看板设置。

产品口径（2026-12-23 第六轮，对照板栗看板）：

- 空间 = 一组看板（项目）+ 一组人。看板概览里的「所属空间」就是它
  （界面原字段叫「所属团队及分组」，按要求改名）。
- 空间的创建者（spaces.created_by）固定不变：**看板的负责人由空间创建者关联**。
  这条权限独立于「管理员」——创建者可能不是管理员，但他是这个空间的主人，
  能给空间里的看板关联负责人。
- 看板状态四档（暂无状态 / 正常进度 / 存在风险 / 偏离进度）是人工表态，
  与「项目阶段」（轮次派生、不可手写）是两件事，互不覆盖。
- 空间管理页本身**仅管理员可见**（接口同样按管理员门禁，不只是前端隐藏）。

所有写操作留审计（audit_logs）。空间成员增删、看板归属与设置都写。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from pmtool.models import (
    AuditLog,
    DevAssignment,
    FollowUp,
    Project,
    Rejection,
    Space,
    SpaceMember,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm

BOARD_STATUSES = ("暂无状态", "正常进度", "存在风险", "偏离进度")

# 看板动态里字段代码 → 人话。没列到的字段回退成字段代码（不猜）。
FIELD_LABELS: dict[str, str] = {
    "name": "看板名称",
    "description": "描述",
    "pm_id": "负责人",
    "assignee_id": "负责人",
    "dev_id": "研发",
    "space_id": "所属空间",
    "board_status": "状态",
    "status": "状态",
    "start_date": "开始日期",
    "end_date": "截止日期",
    "due_at": "截止日期",
    "severity": "严重度",
    "title": "标题",
    "responsibility": "责任归属",
    "result": "结论",
    "source": "来源",
    "role": "角色",
    "resolved_at": "修复时间",
    "verified_at": "验证时间",
    "rejected_at": "打回时间",
    "url": "文档链接",
    "file": "文件",
    "level": "等级",
    "version": "版本",
    "type": "类型",
}

# 时间类字段：审计里存的是 ISO 字符串，给人看要转成「MM-DD HH:mm」
TIME_FIELDS = {"resolved_at", "verified_at", "rejected_at", "due_at"}
# 人员类字段：值可能是 user id，要翻成人名
USER_FIELDS = {"pm_id", "assignee_id", "dev_id"}
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _human_time_local(raw: str) -> str | None:
    """把审计里的 ISO 时间（多为 UTC）转成业务本地时区（Asia/Shanghai）的 `MM-DD HH:mm`。

    之前在 Python 里直接 strftime(dt) 没做时区换算，导致正文里的「修复时间 06:15」
    与右侧本地操作时间「14:15」相差 8 小时（06:15 UTC 就是北京 14:15）。
    """
    from zoneinfo import ZoneInfo

    try:
        dt = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%m-%d %H:%M")


def _human_value(session: Session, field: str, raw: str | None) -> str | None:
    """把审计值翻成人话：UUID 翻人名，ISO 时间转本地，长文本截断。"""
    if raw is None or raw == "":
        return None
    s = str(raw)
    if field in USER_FIELDS and _UUID_RE.match(s):
        u = session.get(User, s)
        if u is None:
            return None
        return u.name
    if _UUID_RE.match(s):
        # 非白名单字段里混入的纯 id 不值得占一行动态
        return None
    if field in TIME_FIELDS:
        fmt = _human_time_local(s)
        if fmt:
            return fmt
    if s.startswith("{") or s.startswith("["):
        return None
    return s if len(s) <= 36 else f"{s[:34]}…"


class SpaceError(Exception):
    """空间操作错误（API 层转 400）。"""


class SpaceNotFound(SpaceError):
    """空间或看板不存在（API 层转 404）。"""


def _uname(session: Session, uid: str | None) -> str | None:
    if not uid:
        return None
    u = session.get(User, uid)
    return u.name if u else None


def _assert_admin(actor: User) -> None:
    perm.assert_is_admin(actor, "管理空间")


# ---------------------------------------------------------------------------
# 权限：看板设置（负责人 / 状态）
# ---------------------------------------------------------------------------
def _space_of(session: Session, project: Project) -> Space | None:
    if not project.space_id:
        return None
    return session.get(Space, project.space_id)


def can_set_board_owner(session: Session, actor: User, project: Project) -> bool:
    """看板负责人：管理员，或这个看板所属空间的创建者。"""
    if perm.is_admin(actor):
        return True
    space = _space_of(session, project)
    return bool(space and space.created_by == actor.id)


def can_set_board_status(session: Session, actor: User, project: Project) -> bool:
    """看板状态：负责人（pm）、空间创建者、管理员。"""
    if can_set_board_owner(session, actor, project):
        return True
    return bool(project.pm_id and project.pm_id == actor.id)


def assert_can_set_owner(session: Session, actor: User, project: Project) -> None:
    if not can_set_board_owner(session, actor, project):
        raise perm.PermissionDenied(
            "只有管理员或这个看板所属空间的创建者能关联负责人"
        )


def assert_can_set_status(session: Session, actor: User, project: Project) -> None:
    if not can_set_board_status(session, actor, project):
        raise perm.PermissionDenied(
            "只有看板负责人、空间创建者或管理员能改看板状态"
        )


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------
def _project_row(session: Session, p: Project, actor: User) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "pm_id": p.pm_id,
        "pm_name": _uname(session, p.pm_id),
        "board_status": p.board_status or BOARD_STATUSES[0],
        "can_set_owner": can_set_board_owner(session, actor, p),
        "can_set_status": can_set_board_status(session, actor, p),
    }


def space_payload(session: Session, sp: Space, actor: User | None = None) -> dict:
    members = session.execute(
        select(SpaceMember, User)
        .join(User, User.id == SpaceMember.user_id)
        .where(SpaceMember.space_id == sp.id)
        .order_by(SpaceMember.joined_at, User.name)
    ).all()
    projects = session.execute(
        select(Project).where(Project.space_id == sp.id).order_by(Project.name)
    ).scalars().all()
    payload = {
        "id": sp.id,
        "name": sp.name,
        "created_by": sp.created_by,
        "creator_name": _uname(session, sp.created_by),
        "created_at": sp.created_at.isoformat() if sp.created_at else None,
        "members": [
            {
                "id": u.id,
                "name": u.name,
                "role": u.role,
                "is_admin": bool(u.is_admin),
                "is_creator": u.id == sp.created_by,
                "joined_at": m.joined_at.isoformat() if m.joined_at else None,
            }
            for m, u in members
        ],
        "projects": [
            _project_row(session, p, actor) if actor else {"id": p.id, "name": p.name}
            for p in projects
        ],
    }
    return payload


def _get_space(session: Session, space_id: str) -> Space:
    sp = session.get(Space, space_id)
    if sp is None:
        raise SpaceNotFound(f"空间不存在: {space_id}")
    return sp


def _get_project(session: Session, project_id: str) -> Project:
    p = session.get(Project, project_id)
    if p is None:
        raise SpaceNotFound(f"项目不存在: {project_id}")
    return p


# ---------------------------------------------------------------------------
# 空间：列 / 建 / 改名 / 删
# ---------------------------------------------------------------------------
def list_spaces(session: Session, actor: User) -> list[dict]:
    """空间列表。产品（product）只读可见，管理员能管。

    读与写分开：产品能看到有哪些空间、里面有哪些项目与成员，
    但改不动（加人、删空间、改归属仍只有管理员能做 —— 见各个写函数）。
    """
    if not perm.can_view_spaces(actor):
        raise perm.PermissionDenied(
            f"你看不了空间列表，你当前是{perm.role_name(actor.role)}"
        )
    rows = session.execute(select(Space).order_by(Space.created_at, Space.name)).scalars().all()
    return [space_payload(session, sp, actor) for sp in rows]


def my_spaces(session: Session, actor: User) -> list[dict]:
    """当前账号所属的空间（含里面的看板），给看板页的「空间」筛选当选项。

    与 list_spaces 的区别就是**不看管理员**：这里只回答「我在哪些空间里」，
    不暴露别人的成员名单与权限位，所以普通成员也能用。
    空间管理页仍然是管理员专属。

    「所属」怎么算（2026-12-24）：数据里有两种成员事实 ——
    空间管理页拉进空间的成员（space_members），以及业务上参与了这个空间的
    项目的人（项目 PM、项目研发、打过回/验过收的 QA、在手工单负责人）。
    老数据里大量项目是后建的，`space_members` 里只有空间创建者，
    只看这张表会让 PM 张敏看到一个「空空间列表」。所以取并集：
        显式空间成员 ∪ 项目 PM ∪ 项目研发 ∪ 验收/打回人 ∪ 有效工单负责人
    """
    # 第一步：算出「我参与的项目 id」
    proj_ids: set[str] = set()
    proj_ids.update(
        session.execute(
            select(Project.id).where(Project.pm_id == actor.id, Project.space_id.is_not(None))
        ).scalars()
    )
    for model, col in (
        (DevAssignment, DevAssignment.dev_id),
        (TestRound, TestRound.tester_id),
    ):
        stmt = (
            select(Project.id)
            .join(model, model.project_id == Project.id)
            .where(col == actor.id, Project.space_id.is_not(None))
        )
        proj_ids.update(session.execute(stmt).scalars())

    # 打回记录挂在 test_rounds 上，多跳一次
    stmt = (
        select(Project.id)
        .join(TestRound, TestRound.project_id == Project.id)
        .join(Rejection, Rejection.test_round_id == TestRound.id)
        .where(Rejection.rejected_by == actor.id, Project.space_id.is_not(None))
    )
    proj_ids.update(session.execute(stmt).scalars())

    stmt = (
        select(Project.id)
        .join(FollowUp, FollowUp.project_id == Project.id)
        .where(
            FollowUp.assignee_id == actor.id,
            FollowUp.superseded_by.is_(None),
            Project.space_id.is_not(None),
        )
    )
    proj_ids.update(session.execute(stmt).scalars())

    space_ids: set[str] = {
        r
        for r in session.execute(
            select(SpaceMember.space_id).where(SpaceMember.user_id == actor.id)
        ).scalars()
        if r
    }
    if proj_ids:
        space_ids.update(
            r
            for r in session.execute(
                select(Project.space_id).where(
                    Project.id.in_(proj_ids), Project.space_id.is_not(None)
                )
            ).scalars()
            if r
        )

    if not space_ids:
        return []

    rows = (
        session.execute(
            select(Space)
            .where(Space.id.in_(space_ids))
            .order_by(Space.created_at, Space.name)
        )
        .scalars()
        .all()
    )
    out = []
    for sp in rows:
        projects = (
            session.execute(
                select(Project)
                .where(Project.space_id == sp.id)
                .order_by(Project.created_at, Project.name)
            )
            .scalars()
            .all()
        )
        out.append(
            {
                "id": sp.id,
                "name": sp.name,
                "projects": [{"id": p.id, "name": p.name} for p in projects],
            }
        )
    return out


def create_space(session: Session, actor: User, name: str) -> dict:
    _assert_admin(actor)
    name = (name or "").strip()
    if not name:
        raise SpaceError("空间名称不能为空")
    if len(name) > 120:
        raise SpaceError(f"空间名称过长（{len(name)} 字，上限 120）")
    dup = session.execute(select(Space).where(Space.name == name)).scalar_one_or_none()
    if dup is not None:
        raise SpaceError(f"空间名称已存在: {name}")

    sp = Space(name=name, created_by=actor.id)
    session.add(sp)
    session.flush()
    # 创建者本身就是第一个成员：不然「我的团队」里空无一人
    session.add(SpaceMember(space_id=sp.id, user_id=actor.id))
    session.flush()
    audit_svc.record_changes(session, "space", sp.id, {"name": (None, name)}, actor.id)
    return space_payload(session, sp, actor)


def rename_space(session: Session, actor: User, space_id: str, name: str) -> dict:
    _assert_admin(actor)
    sp = _get_space(session, space_id)
    name = (name or "").strip()
    if not name:
        raise SpaceError("空间名称不能为空")
    if len(name) > 120:
        raise SpaceError(f"空间名称过长（{len(name)} 字，上限 120）")
    dup = session.execute(
        select(Space).where(Space.name == name, Space.id != sp.id)
    ).scalar_one_or_none()
    if dup is not None:
        raise SpaceError(f"空间名称已存在: {name}")
    old = sp.name
    sp.name = name
    session.flush()
    audit_svc.record_changes(session, "space", sp.id, {"name": (old, name)}, actor.id)
    return space_payload(session, sp, actor)


def delete_space(session: Session, actor: User, space_id: str) -> None:
    """删空间。里面的看板还在（不会连带删项目），所以有看板时先让管理员挪走。"""
    _assert_admin(actor)
    sp = _get_space(session, space_id)
    attached = session.execute(
        select(Project.id).where(Project.space_id == sp.id)
    ).scalars().all()
    if attached:
        raise SpaceError(
            f"空间里还有 {len(attached)} 个看板，先把它们移到别的空间再删"
        )
    for row in session.execute(
        select(SpaceMember).where(SpaceMember.space_id == sp.id)
    ).scalars().all():
        session.delete(row)
    session.flush()
    # 名字先拿出来：delete + flush 之后再读 sp.name 会撞 ObjectDeletedError
    old_name = sp.name
    session.delete(sp)
    session.flush()
    audit_svc.record_changes(session, "space", space_id, {"name": (old_name, None)}, actor.id)


# ---------------------------------------------------------------------------
# 成员
# ---------------------------------------------------------------------------
def add_member(session: Session, actor: User, space_id: str, user_id: str) -> dict:
    _assert_admin(actor)
    sp = _get_space(session, space_id)
    u = session.get(User, user_id)
    if u is None:
        raise SpaceError(f"成员不存在: {user_id}")
    if not u.active:
        raise SpaceError(f"「{u.name}」已停用，不能加进空间")
    exists = session.execute(
        select(SpaceMember).where(
            SpaceMember.space_id == sp.id, SpaceMember.user_id == u.id
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise SpaceError(f"「{u.name}」已经在这个空间里了")
    session.add(SpaceMember(space_id=sp.id, user_id=u.id))
    session.flush()
    audit_svc.record_changes(
        session, "space_member", sp.id, {u.id: (None, u.name)}, actor.id
    )
    return space_payload(session, sp, actor)


def remove_member(session: Session, actor: User, space_id: str, user_id: str) -> dict:
    _assert_admin(actor)
    sp = _get_space(session, space_id)
    if user_id == sp.created_by:
        raise SpaceError("不能把空间创建者移出空间（负责人由创建者关联）")
    row = session.execute(
        select(SpaceMember).where(
            SpaceMember.space_id == sp.id, SpaceMember.user_id == user_id
        )
    ).scalar_one_or_none()
    if row is None:
        raise SpaceError("这个人不在这个空间里")
    u = session.get(User, user_id)
    session.delete(row)
    session.flush()
    audit_svc.record_changes(
        session,
        "space_member",
        sp.id,
        {user_id: (u.name if u else user_id, None)},
        actor.id,
    )
    return space_payload(session, sp, actor)


# ---------------------------------------------------------------------------
# 看板归属 / 负责人 / 状态
# ---------------------------------------------------------------------------
def set_project_space(
    session: Session, actor: User, project_id: str, space_id: str | None
) -> dict:
    """把看板挪进 / 挪出某个空间。仅管理员。"""
    _assert_admin(actor)
    p = _get_project(session, project_id)
    old_space = p.space_id
    if space_id:
        sp = _get_space(session, space_id)
        new_space = sp.id
    else:
        new_space = None
    p.space_id = new_space
    session.flush()
    audit_svc.record_changes(
        session,
        "project",
        p.id,
        {"space_id": (_space_name(session, old_space), _space_name(session, new_space))},
        actor.id,
    )
    return _project_row(session, p, actor)


def _space_name(session: Session, space_id: str | None) -> str | None:
    if not space_id:
        return None
    sp = session.get(Space, space_id)
    return sp.name if sp else None


def set_board_owner(
    session: Session, actor: User, project_id: str, pm_id: str | None
) -> dict:
    """关联负责人。管理员或空间创建者。

    不选（pm_id 为空）时默认当前操作人自己，避免项目变成没人负责；
    候选人可以是任何启用成员，不限角色。
    """
    p = _get_project(session, project_id)
    assert_can_set_owner(session, actor, p)
    target_id = pm_id or actor.id
    u = session.get(User, target_id)
    if u is None:
        raise SpaceError(f"成员不存在: {target_id}")
    if not u.active:
        raise SpaceError(f"「{u.name}」已停用，不能设为负责人")
    old_id = p.pm_id
    p.pm_id = target_id
    session.flush()
    audit_svc.record_changes(
        session,
        "project",
        p.id,
        {"pm_id": (_uname(session, old_id), _uname(session, p.pm_id))},
        actor.id,
    )
    return _project_row(session, p, actor)


def set_board_status(session: Session, actor: User, project_id: str, status: str) -> dict:
    """看板状态（四档人工表态）。"处理中" 之类的流程状态不在这里。"""
    p = _get_project(session, project_id)
    assert_can_set_status(session, actor, p)
    if status not in BOARD_STATUSES:
        raise SpaceError(
            f"看板状态只能是 {' / '.join(BOARD_STATUSES)}，收到的是 {status}"
        )
    old = p.board_status
    p.board_status = status
    session.flush()
    audit_svc.record_changes(
        session, "project", p.id, {"board_status": (old, status)}, actor.id
    )
    return _project_row(session, p, actor)


# ---------------------------------------------------------------------------
# 看板动态（概览右栏）
# ---------------------------------------------------------------------------
# 显示优先级：先看状态/阶段，再看负责人/标题等关键字段
_ACTIVITY_FIELD_ORDER = [
    "status",
    "result",
    "board_status",
    "assignee_id",
    "pm_id",
    "name",
    "title",
    "severity",
]


def _summarize_activity_group(
    session: Session, entity: str, logs: list[AuditLog]
) -> tuple[str, str]:
    """把「同一人对同一对象的同一次操作」归纳成一句话。返回 (正文不含操作人, 类型)。

    正文不含操作人与工单号前缀，由调用方拼装，前端可把操作人和工单号分样式显示。
    """
    by_field: dict[str, AuditLog] = {}
    for lg in logs:  # logs 已按 id 倒序，同字段保留最后一次
        by_field.setdefault(lg.field, lg)

    status_log = by_field.get("status")
    is_create = (
        status_log is not None
        and not (status_log.old_value or "")
        and bool(status_log.new_value)
    )
    if entity == "follow_up" and is_create:
        bits = []
        sev = by_field.get("severity")
        if sev is not None and sev.new_value:
            bits.append(str(sev.new_value))
        if status_log.new_value:
            bits.append(str(status_log.new_value))
        tail = f"（{' · '.join(bits)}）" if bits else ""
        return f"新建了工单{tail}", "create"

    # 项目改名首次写入（name 从空 → 项目名）
    if entity == "project":
        name_log = by_field.get("name")
        if name_log is not None and not (name_log.old_value or "") and name_log.new_value:
            return f"创建了项目「{name_log.new_value}」", "create"

    # 状态变化同时写的时间字段合并进备注，不单独刷屏
    time_notes: list[str] = []
    for tf, tlabel in (("resolved_at", "修复时间"), ("verified_at", "验证时间")):
        tl = by_field.pop(tf, None)
        if tl is None:
            continue
        tv = _human_value(session, tf, tl.new_value)
        if not tv:
            continue
        if status_log is not None:
            time_notes.append(f"{tlabel} {tv}")
        else:
            phrases_time_only = f"{tlabel}设为 {tv}"
            time_notes.append(phrases_time_only)

    phrases: list[str] = []
    ordered = sorted(
        by_field.keys(),
        key=lambda f: (
            _ACTIVITY_FIELD_ORDER.index(f) if f in _ACTIVITY_FIELD_ORDER else 99
        ),
    )
    for f in ordered:
        lg = by_field[f]
        label = FIELD_LABELS.get(f)
        if not label:
            continue
        if f == "board_status":
            label = "看板状态"
        old = _human_value(session, f, lg.old_value)
        new = _human_value(session, f, lg.new_value)
        if lg.old_value not in (None, "") and old is None and new is None:
            continue
        if old is not None and new is not None:
            phrases.append(f"将{label}从「{old}」改为「{new}」")
        elif new is None and old is not None:
            phrases.append(f"清空了{label}")
        elif old is None and new is not None:
            phrases.append(f"{label}设为「{new}」")

    if not phrases and not time_notes:
        return "", "other"
    if not phrases:
        body = "；".join(time_notes)
        return body, "change"
    body = "；".join(phrases)
    if time_notes and status_log is not None:
        body += "（" + "，".join(time_notes) + "）"
    elif time_notes:
        body += "；" + "；".join(time_notes)
    return body, "change"


def project_activity(session: Session, project_id: str, limit: int = 12) -> list[dict]:
    """这个项目的最近动态：来自 audit_logs，按「同一对象 + 同一人 + 同一时刻（1.5 秒内）」合并。

    只读审计表、不新造动态表；把一次操作产生的多个字段合并成一句话，
    工单动态带上工单标题与编号（code）方便扫读。
    """
    fu_rows = session.execute(
        select(FollowUp.id, FollowUp.code, FollowUp.title).where(
            FollowUp.project_id == project_id
        )
    ).all()
    fu_codes = {fid: (code, title) for fid, code, title in fu_rows}
    cond = [
        (AuditLog.entity == "project") & (AuditLog.entity_id == project_id),
    ]
    if fu_codes:
        cond.append(
            (AuditLog.entity == "follow_up") & (AuditLog.entity_id.in_(list(fu_codes)))
        )

    rows = session.execute(
        select(AuditLog)
        .where(or_(*cond))
        .order_by(AuditLog.at.desc(), AuditLog.id.desc())
        .limit(max(limit * 20, 200))
    ).scalars().all()

    # 先按「相邻连续、同一人对同一对象、间隔 ≤ 1.5 秒」归批：不跨人/跨对象合并
    groups: list[list[AuditLog]] = []
    for log in rows:
        if log.field not in FIELD_LABELS:
            continue
        if groups:
            last_g = groups[-1]
            g0 = last_g[-1]
            if (
                g0.entity == log.entity
                and g0.entity_id == log.entity_id
                and g0.actor_id == log.actor_id
                and g0.at
                and log.at
                and abs((g0.at - log.at).total_seconds()) <= 1.5
            ):
                last_g.append(log)
                continue
        groups.append([log])

    out: list[dict] = []
    for g in groups:
        g.sort(key=lambda x: x.id, reverse=True)
        head = g[0]
        actor = _uname(session, head.actor_id) or "系统"
        body, kind = _summarize_activity_group(session, head.entity, g)
        if not body:
            continue
        code = fu_codes.get(head.entity_id, ("", ""))[0] if head.entity == "follow_up" else ""
        title = fu_codes.get(head.entity_id, ("", ""))[1] if head.entity == "follow_up" else ""
        target_label = f"{code} {title}".strip() if head.entity == "follow_up" else ""
        text = f"{actor} {body}"
        if target_label:
            text = f"{actor} 在工单 {code} 中{body}" if kind != "create" else f"{actor} {body}：{code}"
        out.append(
            {
                "id": head.id,
                "at": head.at.isoformat() if head.at else None,
                "actor_name": actor,
                "entity": head.entity,
                "field": head.field,
                "old_value": head.old_value,
                "new_value": head.new_value,
                "kind": kind,
                "target_code": code,
                "target_title": title,
                "target_label": target_label,
                "body": body,
                "text": text,
            }
        )
        if len(out) >= limit:
            break
    return out


@dataclass(frozen=True)
class BoardInfo:
    """概览页要的看板设置快照。"""

    space_id: str | None
    space_name: str | None
    space_created_by: str | None
    space_creator_name: str | None
    board_status: str
    can_set_owner: bool
    can_set_status: bool


def board_info(session: Session, actor: User, project: Project) -> BoardInfo:
    space = _space_of(session, project)
    return BoardInfo(
        space_id=space.id if space else None,
        space_name=space.name if space else None,
        space_created_by=space.created_by if space else None,
        space_creator_name=_uname(session, space.created_by) if space else None,
        board_status=project.board_status or BOARD_STATUSES[0],
        can_set_owner=can_set_board_owner(session, actor, project),
        can_set_status=can_set_board_status(session, actor, project),
    )


__all__ = [
    "BOARD_STATUSES",
    "SpaceError",
    "SpaceNotFound",
    "BoardInfo",
    "assert_can_set_owner",
    "assert_can_set_status",
    "board_info",
    "can_set_board_owner",
    "can_set_board_status",
    "create_space",
    "delete_space",
    "add_member",
    "list_spaces",
    "project_activity",
    "remove_member",
    "rename_space",
    "set_board_owner",
    "set_board_status",
    "set_project_space",
    "space_payload",
]
