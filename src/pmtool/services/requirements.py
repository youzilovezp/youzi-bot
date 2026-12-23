"""需求服务：项目 1:N 需求，需求与它的需求文档严格一对一（1:1）。

层级定位（用户口径 2026-12-23）：
    空间 1:N 项目 1:N 需求
                       ├── 1:N 任务卡片（follow_ups.requirement_id）
                       ├── 1:N 缺陷（defects.requirement_id）
                       └── 0..1 需求文档（requirement_docs，通过 requirements.doc_id UNIQUE 一对一绑定）

「需求文档」是需求身上的一个字段，不再单独维护一个文档池去关联：
- 新建/更新需求时可直接传文档链接（doc_url）或文件（走 update_requirement_file），
  服务层为这条需求创建或更新它专属的那一行 requirement_docs；
- 首次填文档写初始版本快照；后续改链接/版本走 doc_versions.add_version 追加新版本快照，
  保留验收轮次 doc_version 快照的追溯能力；
- 一份文档只能属于一条需求（数据库 UNIQUE + 服务层双重校验）；
- 删除需求时级联删掉它专属的那份文档（外键 CASCADE）。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import (
    Defect,
    FollowUp,
    Project,
    Requirement,
    RequirementDoc,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import doc_versions as dv_svc
from pmtool.services import ledger as ledger_svc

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
        "doc_file_name": doc.file_name if doc else None,
        "doc_updated_at": doc.updated_at.isoformat() if doc and doc.updated_at else None,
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


def _validate_version(version: str | None) -> str | None:
    v = (version or "").strip() or None
    if v and len(v) > 64:
        raise RequirementError("文档版本号过长（上限 64 字）")
    return v


def _write_link_doc(
    session: Session,
    actor: User,
    r: Requirement,
    *,
    url: str,
    version: str | None,
    content: str | None = None,
    note: str | None = None,
) -> None:
    """为需求创建或更新它的专属链接文档（1:1）。"""
    url = (url or "").strip()
    version = _validate_version(version)
    doc = session.get(RequirementDoc, r.doc_id) if r.doc_id else None
    if doc is None:
        try:
            doc = ledger_svc.add_requirement_doc(
                session,
                actor,
                r.project_id,
                r.title,
                url,
                version=version,
                owner_id=r.created_by or actor.id,
                content=content,
                bind_requirement_id=r.id,
            )
        except ledger_svc.LedgerError as e:
            raise RequirementError(str(e)) from e
        r.doc_id = doc.id
    else:
        try:
            dv_svc.add_version(
                session,
                actor,
                r.project_id,
                doc.id,
                version=version if version is not None else doc.version,
                title=r.title,
                url=url,
                content=content,
                note=note or "在需求里更新了文档",
            )
        except ledger_svc.LedgerError as e:
            raise RequirementError(str(e)) from e
    session.flush()


def _write_file_doc(
    session: Session,
    actor: User,
    r: Requirement,
    *,
    file_name: str,
    content_type: str | None,
    content: bytes,
    version: str | None,
) -> None:
    """为需求创建或替换它专属的上传文档（1:1）。"""
    version = _validate_version(version)
    old_doc = session.get(RequirementDoc, r.doc_id) if r.doc_id else None
    # 先解除旧绑定再新建，避免 UNIQUE(doc_id) 冲突；删除旧文档（版本快照随之级联删除）
    try:
        doc = ledger_svc.add_requirement_doc_file(
            session,
            actor,
            r.project_id,
            r.title,
            file_name,
            content_type,
            content,
            version=version,
            owner_id=r.created_by or actor.id,
            bind_requirement_id=r.id,
        )
    except ledger_svc.LedgerError as e:
        raise RequirementError(str(e)) from e
    r.doc_id = doc.id
    session.flush()
    if old_doc is not None and old_doc.id != doc.id:
        session.delete(old_doc)
        session.flush()


def create_requirement(
    session: Session,
    actor: User,
    *,
    project_id: str,
    title: str,
    doc_id: str | None = None,
    doc_url: str | None = None,
    doc_version: str | None = None,
    status: str = "进行中",
) -> dict:
    """建需求。需求文档是需求自己的字段：

    - 传 doc_url：当场创建这条需求专属的需求文档（1:1）；
    - 兼容老调用传 doc_id：只有「该文档属于本项目且尚未被任何其它需求绑定」时才允许挂上，
      不允许两条需求共用一份文档（严格 1:1）。
    """
    proj = session.get(Project, project_id)
    if proj is None:
        raise RequirementNotFound(f"项目不存在: {project_id}")
    ledger_svc.assert_can_maintain(session, actor, project_id)
    if status not in VALID_STATUSES:
        raise RequirementError("需求状态只能是 进行中 / 已完成")

    url = (doc_url or "").strip()
    bound_doc_id = None
    if not url and doc_id:
        doc = session.get(RequirementDoc, doc_id)
        if doc is None:
            raise RequirementError("所选需求文档不存在")
        if doc.project_id != project_id:
            raise RequirementError("只能关联本项目的需求文档")
        taken = session.execute(
            select(Requirement).where(Requirement.doc_id == doc_id)
        ).scalar_one_or_none()
        if taken is not None:
            raise RequirementError(f"这份文档已经属于需求「{taken.title}」；需求与需求文档是一对一关系")
        bound_doc_id = doc_id

    r = Requirement(
        project_id=project_id,
        title=_validate_title(title),
        doc_id=bound_doc_id,
        status=status,
        created_by=actor.id,
    )
    session.add(r)
    session.flush()
    if url:
        _write_link_doc(session, actor, r, url=url, version=doc_version)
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
    ledger_svc.assert_can_maintain(session, actor, r.project_id)
    doc = session.get(RequirementDoc, r.doc_id) if r.doc_id else None
    old = {"title": r.title, "status": r.status, "doc_url": doc.url if doc else None}
    new_doc_url = old["doc_url"]

    if "title" in changes and changes["title"] is not None:
        r.title = _validate_title(changes["title"])
    if "status" in changes and changes["status"] is not None:
        if changes["status"] not in VALID_STATUSES:
            raise RequirementError("需求状态只能是 进行中 / 已完成")
        r.status = changes["status"]

    # 需求文档字段更新：显式清空（doc_url == ""）→ 解绑并删除专属文档；填链接 → 更新
    if "doc_url" in changes:
        url = (changes.get("doc_url") or "").strip()
        ver = changes.get("doc_version")
        if not url:
            if doc is not None:
                r.doc_id = None
                session.flush()
                session.delete(doc)
                session.flush()
            new_doc_url = None
        else:
            _write_link_doc(
                session,
                actor,
                r,
                url=url,
                version=ver,
            )
            new_doc_url = url
    elif "doc_version" in changes and doc is not None:
        _write_link_doc(session, actor, r, url=doc.url, version=changes.get("doc_version"))
        new_doc_url = doc.url
    elif doc is not None and r.title != old["title"]:
        # 需求改名时同步更新它专属文档的标题，保持一份文档一个名字
        doc.title = r.title
        session.flush()

    session.flush()
    curr_map = {"title": r.title, "status": r.status, "doc_url": new_doc_url}
    audit_svc.record_changes(
        session,
        "requirement",
        r.id,
        {k: (old[k], curr_map[k]) for k in old if old[k] != curr_map[k]},
        actor.id,
    )
    return _payload(session, r)


def update_requirement_file(
    session: Session,
    actor: User,
    requirement_id: str,
    *,
    file_name: str,
    content_type: str | None,
    content: bytes,
    doc_version: str | None = None,
) -> dict:
    r = session.get(Requirement, requirement_id)
    if r is None:
        raise RequirementNotFound(f"需求不存在: {requirement_id}")
    ledger_svc.assert_can_maintain(session, actor, r.project_id)
    _write_file_doc(
        session, actor, r,
        file_name=file_name, content_type=content_type, content=content, version=doc_version,
    )
    audit_svc.record_changes(
        session, "requirement", r.id, {"doc_id": (None, r.doc_id)}, actor.id
    )
    return _payload(session, r)


def delete_requirement(session: Session, actor: User, requirement_id: str) -> None:
    """删除需求：它专属的需求文档一并删除；旗下卡片保留并解除挂接；有缺陷时拒删保护数据。"""
    r = session.get(Requirement, requirement_id)
    if r is None:
        raise RequirementNotFound(f"需求不存在: {requirement_id}")
    ledger_svc.assert_can_maintain(session, actor, r.project_id)

    defect_cnt = session.query(Defect).filter(Defect.requirement_id == r.id).count()
    if defect_cnt > 0:
        raise RequirementError(
            f"这条需求下还有 {defect_cnt} 条缺陷，请先删除或改挂这些缺陷后再删除需求"
        )

    doc_id = r.doc_id
    old_title = r.title
    r.doc_id = None
    session.flush()
    if doc_id:
        doc = session.get(RequirementDoc, doc_id)
        if doc is not None:
            session.delete(doc)
    session.delete(r)
    session.flush()
    audit_svc.record_changes(
        session, "requirement", requirement_id, {"title": (old_title, None)}, actor.id
    )
    session.flush()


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
    "delete_requirement",
    "get_requirement",
    "list_requirements",
    "update_requirement",
    "update_requirement_file",
]
