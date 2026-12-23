"""需求服务：项目 1:N 需求；需求关联需求文档（可选）。

层级定位（用户口径）：
    空间 1:N 项目 1:N 需求
                       ├── 1:N 任务卡片（follow_ups.requirement_id，看板上的卡片就是需求下的任务）
                       └── 1:N 缺陷（defects.requirement_id）
    需求文档（requirement_docs）是需求的资料（链接或上传文件），需求用 doc_id 可选关联。
    卡片与缺陷只需要选需求；它们身上的需求文档由需求自动带出来，不用手动再选一遍文档。

字段刻意克制：项目 / 需求名 / 关联需求文档（可选）/ 状态（进行中·已完成）。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import Defect, FollowUp, Project, Requirement, RequirementDoc, User
from pmtool.services import audit as audit_svc

VALID_STATUSES = ("进行中", "已完成")


class RequirementError(Exception):
    """需求操作错误（API 层转 400）。"""


class RequirementNotFound(RequirementError):
    """需求不存在（API 层转 404）。"""


def _uname(session: Session, uid: str | None) -> str | None:
    if not uid:
        return None
    u = session.get(User, uid)
    return u.name if u else None


def _counts(session: Session, req_ids: list[str]) -> tuple[dict[str, int], dict[str, int]]:
    tasks = {rid: 0 for rid in req_ids}
    defects = {rid: 0 for rid in req_ids}
    if not req_ids:
        return tasks, defects
    for rid, n in session.execute(
        select(FollowUp.requirement_id, func.count())
        .where(FollowUp.requirement_id.in_(req_ids), FollowUp.superseded_by.is_(None))
        .group_by(FollowUp.requirement_id)
    ).all():
        tasks[rid] = int(n)
    for rid, n in session.execute(
        select(Defect.requirement_id, func.count())
        .where(Defect.requirement_id.in_(req_ids))
        .group_by(Defect.requirement_id)
    ).all():
        defects[rid] = int(n)
    return tasks, defects


def _payload(
    session: Session, r: Requirement, counts: tuple[dict[str, int], dict[str, int]] | None = None
) -> dict:
    doc = session.get(RequirementDoc, r.doc_id) if r.doc_id else None
    if counts is None:
        counts = _counts(session, [r.id])
    tasks, defects = counts
    return {
        "id": r.id,
        "project_id": r.project_id,
        "title": r.title,
        "doc_id": r.doc_id,
        "doc_title": doc.title if doc else None,
        "doc_url": doc.url if doc else None,
        "doc_version": doc.version if doc else None,
        "status": r.status,
        "created_by": r.created_by,
        "created_by_name": _uname(session, r.created_by),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "task_count": tasks.get(r.id, 0),
        "defect_count": defects.get(r.id, 0),
    }


def list_requirements(session: Session, project_id: str) -> list[dict]:
    rows = session.execute(
        select(Requirement)
        .where(Requirement.project_id == project_id)
        .order_by(Requirement.created_at, Requirement.id)
    ).scalars().all()
    counts = _counts(session, [r.id for r in rows])
    return [_payload(session, r, counts) for r in rows]


def _validate_title(title: str | None) -> str:
    t = (title or "").strip()
    if not t:
        raise RequirementError("需求名称不能为空")
    if len(t) > 200:
        raise RequirementError(f"需求名称过长（{len(t)} 字，上限 200）")
    return t


def _validate_doc(session: Session, project_id: str, doc_id: str | None) -> str | None:
    if not doc_id:
        return None
    doc = session.get(RequirementDoc, doc_id)
    if doc is None:
        raise RequirementError("所选需求文档不存在")
    if doc.project_id != project_id:
        raise RequirementError("只能关联本项目的需求文档")
    return doc.id


def create_requirement(
    session: Session,
    actor: User,
    *,
    project_id: str,
    title: str,
    doc_id: str | None = None,
    status: str = "进行中",
) -> dict:
    proj = session.get(Project, project_id)
    if proj is None:
        raise RequirementNotFound(f"项目不存在: {project_id}")
    if status not in VALID_STATUSES:
        raise RequirementError("需求状态只能是 进行中 / 已完成")
    r = Requirement(
        project_id=project_id,
        title=_validate_title(title),
        doc_id=_validate_doc(session, project_id, doc_id),
        status=status,
        created_by=actor.id,
    )
    session.add(r)
    session.flush()
    audit_svc.record_changes(
        session,
        "requirement",
        r.id,
        {"title": (None, r.title), "status": (None, r.status)},
        actor.id,
    )
    return _payload(session, r)


def update_requirement(
    session: Session, actor: User, requirement_id: str, changes: dict
) -> dict:
    r = session.get(Requirement, requirement_id)
    if r is None:
        raise RequirementNotFound(f"需求不存在: {requirement_id}")
    old = {"title": r.title, "doc_id": r.doc_id, "status": r.status}
    if "title" in changes and changes["title"] is not None:
        r.title = _validate_title(changes["title"])
    if "doc_id" in changes:
        r.doc_id = _validate_doc(session, r.project_id, changes["doc_id"])
    if "status" in changes and changes["status"] is not None:
        if changes["status"] not in VALID_STATUSES:
            raise RequirementError("需求状态只能是 进行中 / 已完成")
        r.status = changes["status"]
    session.flush()
    audit_svc.record_changes(
        session,
        "requirement",
        r.id,
        {k: (old[k], getattr(r, k)) for k in old if old[k] != getattr(r, k)},
        actor.id,
    )
    return _payload(session, r)


def get_requirement(session: Session, requirement_id: str) -> Requirement:
    r = session.get(Requirement, requirement_id)
    if r is None:
        raise RequirementNotFound(f"需求不存在: {requirement_id}")
    return r


__all__ = [
    "RequirementError",
    "RequirementNotFound",
    "VALID_STATUSES",
    "create_requirement",
    "get_requirement",
    "list_requirements",
    "update_requirement",
]
