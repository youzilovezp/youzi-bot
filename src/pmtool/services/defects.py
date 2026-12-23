"""缺陷管理服务。

层级关系（一条不改的链）：
    空间 1:N 项目 1:N 需求（requirement_docs）1:N 缺陷（defects）

设计克制 —— 缺陷只保留最核心的字段：
    所属需求 / 标题 / 详情 / 严重度 / 状态 / 负责人 / 创建人 / 创建时间。
项目与空间不冗余落在缺陷上，从需求反查（改归属只改一处，不会对不上）。

权限：登录成员都可登记与更新（小团队里缺陷是谁发现谁记，跟快速跟进工单一致）。
写入留审计（audit_logs），字段改动可追溯；不另造时间线/评论/通知表。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import (
    Defect,
    Project,
    Requirement,
    RequirementDoc,
    Space,
    User,
)
from pmtool.services import audit as audit_svc


class DefectError(Exception):
    """缺陷操作错误（API 层转 400）。"""


class DefectNotFound(DefectError):
    """缺陷或所属需求不存在（API 层转 404）。"""


VALID_SEVERITIES = ("P0", "P1", "P2", "P3")
DEFECT_STATUSES = ("待处理", "处理中", "已关闭")


def _user_name_map(session: Session, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    rows = session.execute(select(User.id, User.name).where(User.id.in_(ids))).all()
    return {uid: name for uid, name in rows}


def _project_maps(
    session: Session, project_ids: set[str]
) -> tuple[dict[str, Project], dict[str, Space]]:
    if not project_ids:
        return {}, {}
    projects = {
        p.id: p
        for p in session.execute(
            select(Project).where(Project.id.in_(project_ids))
        ).scalars()
    }
    space_ids = {p.space_id for p in projects.values() if p.space_id}
    spaces: dict[str, Space] = {}
    if space_ids:
        spaces = {
            s.id: s
            for s in session.execute(
                select(Space).where(Space.id.in_(space_ids))
            ).scalars()
        }
    return projects, spaces


def _payload(
    session: Session,
    d: Defect,
    *,
    reqs: dict[str, Requirement],
    docs: dict[str, RequirementDoc],
    projects: dict[str, Project],
    spaces: dict[str, Space],
    users: dict[str, str],
) -> dict:
    req = reqs.get(d.requirement_id)
    doc = docs.get(req.doc_id) if req and req.doc_id else None
    project = projects.get(req.project_id) if req else None
    space = spaces.get(project.space_id) if project and project.space_id else None
    return {
        "id": d.id,
        "title": d.title,
        "detail": d.detail,
        "severity": d.severity,
        "status": d.status,
        "requirement_id": d.requirement_id,
        "requirement_title": req.title if req else None,
        "doc_id": doc.id if doc else None,
        "doc_title": doc.title if doc else None,
        "doc_url": doc.url if doc else None,
        "project_id": req.project_id if req else None,
        "project_name": project.name if project else None,
        "space_id": project.space_id if project else None,
        "space_name": space.name if space else None,
        "assignee_id": d.assignee_id,
        "assignee_name": users.get(d.assignee_id) if d.assignee_id else None,
        "created_by": d.created_by,
        "created_by_name": users.get(d.created_by) if d.created_by else None,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def _many_payload(session: Session, defects: list[Defect]) -> list[dict]:
    req_ids = {d.requirement_id for d in defects}
    reqs: dict[str, Requirement] = {}
    if req_ids:
        reqs = {
            r.id: r
            for r in session.execute(
                select(Requirement).where(Requirement.id.in_(req_ids))
            ).scalars()
        }
    doc_ids = {r.doc_id for r in reqs.values() if r.doc_id}
    docs: dict[str, RequirementDoc] = {}
    if doc_ids:
        docs = {
            doc.id: doc
            for doc in session.execute(
                select(RequirementDoc).where(RequirementDoc.id.in_(doc_ids))
            ).scalars()
        }
    project_ids = {r.project_id for r in reqs.values()}
    projects, spaces = _project_maps(session, project_ids)
    user_ids = {d.assignee_id for d in defects if d.assignee_id}
    user_ids |= {d.created_by for d in defects if d.created_by}
    users = _user_name_map(session, user_ids)
    return [
        _payload(
            session, d, reqs=reqs, docs=docs, projects=projects, spaces=spaces, users=users
        )
        for d in defects
    ]


def list_defects(
    session: Session,
    *,
    space_id: str | None = None,
    project_id: str | None = None,
    requirement_id: str | None = None,
    status: str | None = None,
    severity: str | None = None,
) -> list[dict]:
    """缺陷列表：可按空间 / 项目 / 需求 / 状态 / 严重度过滤。"""
    stmt = (
        select(Defect)
        .join(Requirement, Requirement.id == Defect.requirement_id)
        .join(Project, Project.id == Requirement.project_id)
    )
    if space_id:
        stmt = stmt.where(Project.space_id == space_id)
    if project_id:
        stmt = stmt.where(Requirement.project_id == project_id)
    if requirement_id:
        stmt = stmt.where(Defect.requirement_id == requirement_id)
    if status:
        stmt = stmt.where(Defect.status == status)
    if severity:
        stmt = stmt.where(Defect.severity == severity)
    rows = session.execute(
        stmt.order_by(Defect.created_at.desc(), Defect.id.desc())
    ).scalars().all()
    return _many_payload(session, list(rows))


def _require_req(session: Session, requirement_id: str) -> Requirement:
    req = session.get(Requirement, requirement_id)
    if req is None:
        raise DefectNotFound(f"所属需求不存在: {requirement_id}")
    return req


def _normalize_title(title: str | None) -> str:
    text = (title or "").strip()
    if not text:
        raise DefectError("缺陷标题不能为空")
    if len(text) > 200:
        raise DefectError(f"缺陷标题过长（{len(text)} 字，上限 200）")
    return text


def _normalize_detail(detail: str | None) -> str | None:
    text = (detail or "").strip()
    if not text:
        return None
    if len(text) > 5000:
        raise DefectError("详情过长（上限 5000 字）")
    return text


def _validate_severity(severity: str) -> str:
    if severity not in VALID_SEVERITIES:
        raise DefectError(
            f"严重度只能是 {'/'.join(VALID_SEVERITIES)}，收到的是 {severity}"
        )
    return severity


def _validate_status(status: str) -> str:
    if status not in DEFECT_STATUSES:
        raise DefectError(f"状态只能是 {' / '.join(DEFECT_STATUSES)}，收到的是 {status}")
    return status


def _validate_assignee(session: Session, assignee_id: str | None) -> str | None:
    if not assignee_id:
        return None
    user = session.get(User, assignee_id)
    if user is None:
        raise DefectError(f"负责人不存在: {assignee_id}")
    if not user.active:
        raise DefectError(f"「{user.name}」已停用，不能指派")
    return user.id


def create_defect(
    session: Session,
    actor: User,
    *,
    requirement_id: str,
    title: str,
    detail: str | None = None,
    severity: str = "P2",
    assignee_id: str | None = None,
) -> dict:
    """登记一条缺陷（登录成员都可）。"""
    req = _require_req(session, requirement_id)
    d = Defect(
        requirement_id=req.id,
        title=_normalize_title(title),
        detail=_normalize_detail(detail),
        severity=_validate_severity(severity),
        status="待处理",
        assignee_id=_validate_assignee(session, assignee_id),
        created_by=actor.id,
    )
    session.add(d)
    session.flush()
    audit_svc.record_changes(
        session,
        "defect",
        d.id,
        {"severity": (None, d.severity), "status": (None, d.status)},
        actor.id,
    )
    return _many_payload(session, [d])[0]


def update_defect(
    session: Session, actor: User, defect_id: str, changes: dict
) -> dict:
    """更新缺陷的核心字段（未传的字段不动；assignee_id 传 None 表示清空）。"""
    d = session.get(Defect, defect_id)
    if d is None:
        raise DefectNotFound(f"缺陷不存在: {defect_id}")

    old = {
        "requirement_id": d.requirement_id,
        "title": d.title,
        "detail": d.detail,
        "severity": d.severity,
        "status": d.status,
        "assignee_id": d.assignee_id,
    }
    if "requirement_id" in changes and changes["requirement_id"] is not None:
        d.requirement_id = _require_req(session, changes["requirement_id"]).id
    if "title" in changes and changes["title"] is not None:
        d.title = _normalize_title(changes["title"])
    if "detail" in changes:
        d.detail = _normalize_detail(changes["detail"])
    if "severity" in changes and changes["severity"] is not None:
        d.severity = _validate_severity(changes["severity"])
    if "status" in changes and changes["status"] is not None:
        d.status = _validate_status(changes["status"])
    if "assignee_id" in changes:
        d.assignee_id = _validate_assignee(session, changes["assignee_id"])
    session.flush()

    audit_svc.record_changes(
        session,
        "defect",
        d.id,
        {
            field: (old[field], getattr(d, field))
            for field in old
            if old[field] != getattr(d, field)
        },
        actor.id,
    )
    return _many_payload(session, [d])[0]


__all__ = [
    "DEFECT_STATUSES",
    "DefectError",
    "DefectNotFound",
    "VALID_SEVERITIES",
    "create_defect",
    "list_defects",
    "update_defect",
]
