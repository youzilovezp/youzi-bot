"""项目台账服务：建项目、指派研发、里程碑、需求文档、进展流水、阻塞项。

对应 docs/01-solution-v2.md 1.1 的「能改什么」一列：
    PM：project / requirement_doc / milestone / dev_assignment
    lead：以上全部

为什么单独一个模块（不塞进 commands.py）：
    这些是**台账维护**（低频、非业绩字段），与「验收打回命令」性质不同。
    业绩字段（responsibility / rejected_at / verified_at）仍然只能走
    services/commands.py 的原子命令，这个模块**完全不碰**那些字段。

所有写操作都留审计（audit_logs）。项目阶段仍由轮次派生，这里**不写 status**
（docs/01 3.1：阶段状态唯一权威是轮次，不落库、不允许手工维护）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import (
    Blocker,
    DevAssignment,
    Milestone,
    ProgressEntry,
    Project,
    Requirement,
    RequirementDoc,
    RequirementDocVersion,
    Space,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services import project_members as pm_svc
from pmtool.services.commands_base import enqueue_notice

# 需求文档正文快照的字数上限（纯文本，防把整本需求书塞进来）
MAX_DOC_CONTENT_LEN = 20000
# 上传的需求文档文件大小上限（字节存进 bytea，不是对象存储）
MAX_DOC_FILE_BYTES = 5 * 1024 * 1024


class LedgerError(Exception):
    """台账操作错误（API 层转 400）。"""


class LedgerNotFound(LedgerError):
    """对象不存在（API 层转 404）。"""


# ---------------------------------------------------------------------------
# 权限：台账维护只有 PM（所管项目）与 lead
# ---------------------------------------------------------------------------
def assert_can_maintain(session: Session, actor: User, project_id: str) -> Project:
    """校验「能否维护这个项目的台账」。返回项目对象。

    规则（2026-12-24 角色改造后）：
    - 管理员（admin / is_admin）全部可以；
    - 项目负责人（projects.pm_id，不论本人角色）可以；
    - **项目级成员**（project_members 里有他）也可以 ——
      权限随项目走：他在项目里是什么身份，就能在项目里做什么。
      没有这条的话，权限只能全局一刀切，换个项目就得换个人。
    - 其它人越权 403。
    """
    project = session.get(Project, project_id)
    if project is None:
        raise LedgerNotFound(f"项目不存在: {project_id}")

    if perm.is_admin(actor):
        return project
    if project.pm_id and project.pm_id == actor.id:
        return project
    if perm.project_role(session, project_id, actor.id):
        return project
    raise perm.PermissionDenied(
        "只有项目成员、项目负责人或管理员能维护这个项目的台账"
    )


# ---------------------------------------------------------------------------
# 建项目
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ProjectResult:
    id: str
    name: str
    pm_id: str | None


def create_project(
    session: Session,
    actor: User,
    name: str,
    description: str | None = None,
    pm_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    space_id: str | None = None,
) -> ProjectResult:
    """建项目。只有管理员能建（B1 决策：去掉 pm 角色后，建项目归管理员）。

    负责人默认创建人自己（不选 pm_id 时一律回落到 actor.id，不再出现空负责人），
    负责人候选不限角色；建完项目的人对自己负责的项目的台账有维护权限。

    space_id 可选：从看板的「添加卡片 → 新建项目」建项目时直接落到当前空间，
    不用分两步建完再挪（权限仍按建项目规则，不因传了 space_id 放宽）。
    """
    if not perm.is_admin(actor):
        raise perm.PermissionDenied(
            "只有管理员能建项目"
        )

    space = None
    if space_id:
        space = session.get(Space, space_id)
        if space is None:
            raise LedgerError(f"空间不存在: {space_id}")

    name = (name or "").strip()
    if not name:
        raise LedgerError("项目名不能为空")
    if len(name) > 200:
        raise LedgerError(f"项目名过长（{len(name)} 字，上限 200）")

    # 负责人不选时默认创建人自己；指定了则校验成员存在且未停用（不限角色）
    owner_id = pm_id or actor.id
    owner = session.get(User, owner_id)
    if owner is None:
        raise LedgerError(f"负责人不存在: {owner_id}")
    if not owner.active:
        raise LedgerError(f"「{owner.name}」已停用，不能设为负责人")

    proj = Project(
        name=name,
        description=description,
        pm_id=owner_id,
        start_date=start_date,
        end_date=end_date,
        space_id=space.id if space else None,
    )
    session.add(proj)
    session.flush()

    audit_svc.record_changes(
        session,
        "project",
        proj.id,
        {
            "name": (None, proj.name),
            "pm_id": (None, proj.pm_id),
            "space_id": (None, space.name if space else None),
        },
        actor.id,
    )
    _init_project_members(session, proj.id, owner_id, actor.id)
    return ProjectResult(id=proj.id, name=proj.name, pm_id=proj.pm_id)


def _init_project_members(
    session: Session,
    project_id: str,
    owner_id: str | None,
    creator_id: str | None = None,
) -> None:
    """建项目时初始化项目级成员（权限随项目走）。"""
    pm_svc.init_project_members(session, project_id, owner_id, creator_id)


# ---------------------------------------------------------------------------
# 指派研发（dev_assignment 是业绩归属单元，必须有）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AssignmentResult:
    id: str
    project_id: str
    dev_id: str
    role: str


def assign_dev(
    session: Session,
    actor: User,
    project_id: str,
    dev_id: str,
    role: str = "主责",
    assigned_at: datetime | None = None,
) -> AssignmentResult:
    """指派研发（新建 dev_assignment）。**仅管理员**。

    B1 决策（2026-12-24）：去掉 pm 角色后，建项目与指派研发都归管理员。
    这里不用 assert_can_maintain（那个允许项目成员维护台账）——
    指派是**业绩归属单元**，谁能指派谁负责，权限必须收紧到管理员。

    注意：dev_assignment 是业绩归属单元，`origin_assignment_id` 指向它，
    所以这里**不覆盖**已有接手记录（转手 = 先结束旧记录再建新的）。
    """
    if not perm.is_admin(actor):
        raise perm.PermissionDenied("只有管理员能指派研发")
    assert_can_maintain(session, actor, project_id)

    if role not in ("主责", "协作"):
        raise LedgerError(f"接手角色只能是 主责 或 协作，收到的是 {role}")

    dev = session.get(User, dev_id)
    if dev is None:
        raise LedgerError(f"成员不存在: {dev_id}")
    if dev.role != "dev":
        raise LedgerError(f"被指派人角色不对: {dev.name}({dev.role})，只能指派研发")

    # 同一项目同一人已有在办的接手记录 → 拒（避免同一人两条在办记录把归属搞乱）
    existing = (
        session.query(DevAssignment)
        .filter(
            DevAssignment.project_id == project_id,
            DevAssignment.dev_id == dev_id,
            DevAssignment.ended_at.is_(None),
        )
        .first()
    )
    if existing is not None:
        raise LedgerError(
            f"「{dev.name}」在此项目已有在办的接手记录（{existing.role}），无需重复指派"
        )

    asg = DevAssignment(
        project_id=project_id,
        dev_id=dev_id,
        role=role,
        assigned_at=assigned_at or datetime.now(timezone.utc),
    )
    session.add(asg)
    session.flush()

    # 被指派 = 他在这个项目里是研发：项目成员表要跟上，
    # 否则他在项目里没有身份，提交验收会被门禁拦掉。
    pm_svc.sync_assignment(session, project_id, dev_id)

    audit_svc.record_changes(
        session,
        "dev_assignment",
        asg.id,
        {
            "project_id": (None, asg.project_id),
            "dev_id": (None, asg.dev_id),
            "role": (None, asg.role),
        },
        actor.id,
    )
    # 通知被指派的研发本人：接手记录已建立，他需要知道这件事
    enqueue_notice(
        session,
        "dev.assigned",
        asg.id,
        payload=json.dumps(
            {
                "assignment_id": asg.id,
                "project_id": asg.project_id,
                "dev_id": asg.dev_id,
                "role": asg.role,
                # 发件人：通知页按「我收到的 / 我发出的」收拢，没它分不出是我指派的
                "actor_id": actor.id,
            },
            ensure_ascii=False,
        ),
    )
    return AssignmentResult(
        id=asg.id, project_id=asg.project_id, dev_id=asg.dev_id, role=asg.role
    )


def end_assignment(
    session: Session, actor: User, assignment_id: str
) -> AssignmentResult:
    """结束接手记录（转手第一步）。PM 所管项目 / lead。

    结束之后接手人不再背后续轮次（新的 origin_assignment_id 指向新记录）。
    """
    asg = session.get(DevAssignment, assignment_id)
    if asg is None:
        raise LedgerNotFound(f"接手记录不存在: {assignment_id}")
    assert_can_maintain(session, actor, asg.project_id)

    if asg.ended_at is not None:
        raise LedgerError("该接手记录已结束")

    asg.ended_at = datetime.now(timezone.utc)
    session.flush()
    audit_svc.record_changes(
        session, "dev_assignment", asg.id, {"ended_at": (None, asg.ended_at)}, actor.id
    )
    return AssignmentResult(
        id=asg.id, project_id=asg.project_id, dev_id=asg.dev_id, role=asg.role
    )


# ---------------------------------------------------------------------------
# 里程碑 / 需求文档 / 进展流水 / 阻塞项（台账维护，非业绩字段）
# ---------------------------------------------------------------------------
def add_milestone(
    session: Session,
    actor: User,
    project_id: str,
    name: str,
    planned_at: date | None = None,
) -> Milestone:
    """新建里程碑（初始状态「未开始」）。状态转移仍走 transition_milestone。"""
    assert_can_maintain(session, actor, project_id)

    name = (name or "").strip()
    if not name:
        raise LedgerError("里程碑名不能为空")
    if len(name) > 200:
        raise LedgerError(f"里程碑名过长（{len(name)} 字，上限 200）")

    ms = Milestone(project_id=project_id, name=name, planned_at=planned_at, status="未开始")
    session.add(ms)
    session.flush()
    audit_svc.record_changes(
        session,
        "milestone",
        ms.id,
        {"name": (None, ms.name), "status": (None, ms.status)},
        actor.id,
    )
    return ms


def _bind_doc_to_requirement(
    session: Session,
    doc: RequirementDoc,
    actor_id: str,
    bind_requirement_id: str | None = None,
) -> Requirement:
    """保证需求文档 1:1 归属于一条需求（不会留下游离的需求文档）。

    - 指定了 bind_requirement_id：校验同项目且尚未绑文档，把 doc 挂上去；
    - 未指定：优先挂同项目同名且尚未绑文档的需求；没有再自动新建一条需求承载它。
    """
    if bind_requirement_id:
        req = session.get(Requirement, bind_requirement_id)
        if req is None or req.project_id != doc.project_id:
            raise LedgerError("所属需求不存在或不属于该项目")
        if req.doc_id and req.doc_id != doc.id:
            raise LedgerError(f"需求「{req.title}」已经有一份需求文档（需求与需求文档一对一）")
        req.doc_id = doc.id
        session.flush()
        return req

    candidates = (
        session.query(Requirement)
        .filter(Requirement.project_id == doc.project_id, Requirement.title == doc.title)
        .order_by(Requirement.created_at, Requirement.id)
        .all()
    )
    free = next((r for r in candidates if not r.doc_id), None)
    if free is not None:
        free.doc_id = doc.id
        session.flush()
        return free

    req = Requirement(
        project_id=doc.project_id,
        title=doc.title,
        doc_id=doc.id,
        status="进行中",
        created_by=actor_id,
    )
    session.add(req)
    session.flush()
    audit_svc.record_changes(
        session, "requirement", req.id, {"title": (None, req.title), "status": (None, req.status)}, actor_id
    )
    return req


def add_requirement_doc(
    session: Session,
    actor: User,
    project_id: str,
    title: str,
    url: str,
    version: str | None = None,
    owner_id: str | None = None,
    content: str | None = None,
    bind_requirement_id: str | None = None,
) -> RequirementDoc:
    """登记需求文档索引（正文在外部系统，这里只存 url + version + 版本快照）。

    同时写一条初始版本快照（requirement_doc_versions）：版本历史与在线预览的起点。
    后续「登记新版本」走 services/doc_versions.py 的 add_version。
    """
    assert_can_maintain(session, actor, project_id)

    title = (title or "").strip()
    url = (url or "").strip()
    if not title:
        raise LedgerError("文档标题不能为空")
    if len(title) > 200:
        raise LedgerError(f"文档标题过长（{len(title)} 字，上限 200）")
    if not url:
        raise LedgerError("文档链接不能为空")
    if len(url) > 500:
        raise LedgerError(f"文档链接过长（{len(url)} 字，上限 500）")
    if version and len(version) > 64:
        raise LedgerError(f"文档版本过长（{len(version)} 字，上限 64）")
    if content is not None and len(content) > MAX_DOC_CONTENT_LEN:
        raise LedgerError(f"正文快照过长（{len(content)} 字，上限 {MAX_DOC_CONTENT_LEN}）")

    doc = RequirementDoc(
        project_id=project_id,
        title=title,
        url=url,
        version=version,
        owner_id=owner_id,
    )
    session.add(doc)
    session.flush()
    # 初始版本快照：版本历史与在线预览的起点
    session.add(
        RequirementDocVersion(
            doc_id=doc.id,
            version=doc.version,
            title=doc.title,
            url=doc.url,
            content=content,
            created_by=actor.id,
        )
    )
    audit_svc.record_changes(
        session,
        "requirement_doc",
        doc.id,
        {"title": (None, doc.title), "url": (None, doc.url), "version": (None, doc.version)},
        actor.id,
    )
    _bind_doc_to_requirement(session, doc, actor.id, bind_requirement_id)
    return doc


def add_requirement_doc_file(
    session: Session,
    actor: User,
    project_id: str,
    title: str,
    file_name: str,
    content_type: str | None,
    content: bytes,
    version: str | None = None,
    owner_id: str | None = None,
    bind_requirement_id: str | None = None,
) -> RequirementDoc:
    """登记一份上传上来的需求文档（另一种是贴链接，走 add_requirement_doc）。

    文件字节存进 `requirement_docs.file_content`，`url` 指向下载端点，
    这样列表、版本快照、打开入口对两种登记方式长得一样。
    """
    assert_can_maintain(session, actor, project_id)

    title = (title or "").strip()
    file_name = (file_name or "").strip()
    if not title:
        raise LedgerError("文档标题不能为空")
    if len(title) > 200:
        raise LedgerError(f"文档标题过长（{len(title)} 字，上限 200）")
    if not file_name:
        raise LedgerError("请选择一个文件")
    if len(file_name) > 255:
        raise LedgerError("文件名过长（上限 255）")
    if not content:
        raise LedgerError("文件是空的")
    if len(content) > MAX_DOC_FILE_BYTES:
        raise LedgerError(
            f"文件过大（{len(content) // 1024} KB），上限 {MAX_DOC_FILE_BYTES // 1024 // 1024} MB"
        )
    if version and len(version) > 64:
        raise LedgerError(f"文档版本过长（{len(version)} 字，上限 64）")

    doc = RequirementDoc(
        project_id=project_id,
        title=title,
        url="",
        version=version,
        owner_id=owner_id,
        file_name=file_name,
        file_content_type=(content_type or None),
        file_size=len(content),
        file_content=content,
    )
    session.add(doc)
    session.flush()
    # 下载地址要带 doc.id，所以建完行才填
    doc.url = f"/api/projects/{project_id}/docs/{doc.id}/file"
    session.add(
        RequirementDocVersion(
            doc_id=doc.id,
            version=doc.version,
            title=doc.title,
            url=doc.url,
            created_by=actor.id,
        )
    )
    audit_svc.record_changes(
        session,
        "requirement_doc",
        doc.id,
        {
            "title": (None, doc.title),
            "file": (None, f"{file_name}（{doc.file_size} 字节）"),
            "version": (None, doc.version),
        },
        actor.id,
    )
    _bind_doc_to_requirement(session, doc, actor.id, bind_requirement_id)
    return doc


def add_progress_entry(
    session: Session, actor: User, project_id: str, body: str
) -> ProgressEntry:
    """写一条进展流水。只增不改（没有 update / delete 入口）。"""
    assert_can_maintain(session, actor, project_id)

    body = (body or "").strip()
    if not body:
        raise LedgerError("进展内容不能为空")

    entry = ProgressEntry(project_id=project_id, author_id=actor.id, body=body)
    session.add(entry)
    session.flush()
    audit_svc.record_changes(
        session, "progress_entry", entry.id, {"body": (None, entry.body)}, actor.id
    )
    return entry


def add_blocker(
    session: Session,
    actor: User,
    project_id: str,
    title: str,
    level: str = "中",
    owner_id: str | None = None,
) -> Blocker:
    """登记阻塞项。"""
    assert_can_maintain(session, actor, project_id)

    title = (title or "").strip()
    if not title:
        raise LedgerError("阻塞项标题不能为空")
    if len(title) > 200:
        raise LedgerError(f"阻塞项标题过长（{len(title)} 字，上限 200）")
    if level not in ("高", "中", "低"):
        raise LedgerError(f"阻塞级别只能是 高 / 中 / 低，收到的是 {level}")

    blk = Blocker(project_id=project_id, title=title, level=level, owner_id=owner_id)
    session.add(blk)
    session.flush()
    audit_svc.record_changes(
        session, "blocker", blk.id, {"title": (None, blk.title), "level": (None, blk.level)}, actor.id
    )
    return blk


def clear_blocker(session: Session, actor: User, blocker_id: str) -> Blocker:
    """解除阻塞项（写 cleared_at；不删记录）。"""
    blk = session.get(Blocker, blocker_id)
    if blk is None:
        raise LedgerNotFound(f"阻塞项不存在: {blocker_id}")
    assert_can_maintain(session, actor, blk.project_id)

    if blk.cleared_at is not None:
        raise LedgerError("该阻塞项已解除")

    blk.cleared_at = datetime.now(timezone.utc)
    session.flush()
    audit_svc.record_changes(
        session, "blocker", blk.id, {"cleared_at": (None, blk.cleared_at)}, actor.id
    )
    return blk


__all__ = [
    "LedgerError",
    "LedgerNotFound",
    "ProjectResult",
    "AssignmentResult",
    "assert_can_maintain",
    "create_project",
    "assign_dev",
    "end_assignment",
    "add_milestone",
    "add_requirement_doc",
    "add_requirement_doc_file",
    "add_progress_entry",
    "add_blocker",
    "clear_blocker",
]
