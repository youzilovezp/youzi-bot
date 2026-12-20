"""需求文档版本快照：在线预览 + 版本 diff。

对应需求 1「项目管理工具」的缺口：需求文档只存索引 + 外链，不做在线预览与版本 diff。

正文在外部系统（飞书文档 / GitHub），本系统存索引 + 每个版本的快照：
- 快照内容：标题 / 链接 / 版本号 / 可选正文快照（纯文本）/ 变更说明 / 记录人 / 时间
- 登记新版本 = 追加一条快照 + 更新 requirement_docs 当前字段（updated_at 由系统写）
- 旧快照不覆盖：旧验收轮次仍指向当时那一版的快照（docs/01 1.3）
- 在线预览：读版本快照的正文
- 版本 diff：字段级比较 + 正文按行的增删对比（difflib.SequenceMatcher）
"""

from __future__ import annotations

import difflib
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import RequirementDoc, RequirementDocVersion, User
from pmtool.services import audit as audit_svc
from pmtool.services.ledger import (
    MAX_DOC_CONTENT_LEN,
    LedgerError,
    LedgerNotFound,
    assert_can_maintain,
)

# diff 最多返回这么多行（正文上限 20000 字，逐行对比可能上千行）
MAX_DIFF_LINES = 400


def get_doc_for_project(session: Session, project_id: str, doc_id: str) -> RequirementDoc:
    """取项目下的文档；不存在或不属于该项目 → LedgerNotFound（API 404）。"""
    doc = session.get(RequirementDoc, doc_id)
    if doc is None or doc.project_id != project_id:
        raise LedgerNotFound(f"需求文档不存在: {doc_id}")
    return doc


def list_versions(session: Session, doc_id: str) -> list[RequirementDocVersion]:
    """一个文档的全部版本快照（新的在前）。"""
    return (
        session.query(RequirementDocVersion)
        .filter(RequirementDocVersion.doc_id == doc_id)
        .order_by(
            RequirementDocVersion.created_at.desc(),
            RequirementDocVersion.id.desc(),
        )
        .all()
    )


def get_version(session: Session, doc_id: str, version_id: str) -> RequirementDocVersion:
    """取某个版本快照；不属于该文档 → NotFound。"""
    v = session.get(RequirementDocVersion, version_id)
    if v is None or v.doc_id != doc_id:
        raise LedgerNotFound(f"版本不存在: {version_id}")
    return v


def add_version(
    session: Session,
    actor: User,
    project_id: str,
    doc_id: str,
    *,
    version: str | None = None,
    title: str | None = None,
    url: str | None = None,
    content: str | None = None,
    note: str | None = None,
) -> RequirementDocVersion:
    """登记新版本：追加一条版本快照，并把文档当前字段更新到新版本。

    未传的标题 / 链接 / 版本号沿用文档当前值。
    """
    assert_can_maintain(session, actor, project_id)
    doc = get_doc_for_project(session, project_id, doc_id)

    new_title = (title if title is not None else doc.title or "").strip()
    new_url = (url if url is not None else doc.url or "").strip()
    new_version = version if version is not None else doc.version
    if new_version is not None:
        new_version = new_version.strip() or None

    if not new_title:
        raise LedgerError("文档标题不能为空")
    if len(new_title) > 200:
        raise LedgerError(f"文档标题过长（{len(new_title)} 字，上限 200）")
    if not new_url:
        raise LedgerError("文档链接不能为空")
    if len(new_url) > 500:
        raise LedgerError(f"文档链接过长（{len(new_url)} 字，上限 500）")
    if new_version and len(new_version) > 64:
        raise LedgerError(f"文档版本过长（{len(new_version)} 字，上限 64）")
    if content is not None and len(content) > MAX_DOC_CONTENT_LEN:
        raise LedgerError(f"正文快照过长（{len(content)} 字，上限 {MAX_DOC_CONTENT_LEN}）")

    old = {"title": doc.title, "url": doc.url, "version": doc.version}
    doc.title = new_title
    doc.url = new_url
    doc.version = new_version
    doc.updated_at = datetime.now(timezone.utc)

    snap = RequirementDocVersion(
        doc_id=doc.id,
        version=new_version,
        title=new_title,
        url=new_url,
        content=content,
        note=(note or "").strip() or None,
        created_by=actor.id,
    )
    session.add(snap)
    session.flush()

    changes = {k: (old[k], getattr(doc, k)) for k in old if old[k] != getattr(doc, k)}
    if changes:
        audit_svc.record_changes(
            session, "requirement_doc", doc.id, changes, actor.id
        )
    return snap


def diff_versions(a: RequirementDocVersion, b: RequirementDocVersion) -> dict:
    """两个版本快照的差异：字段级 + 正文按行。

    返回：
    {
      "fields": {"title": {"from":..., "to":..., "changed": bool}, "url":..., "version":...},
      "content": {"changed": bool, "added": n, "removed": n, "ops": [...], "truncated": bool}
    }
    ops 每项 {op: "equal"|"add"|"del", text: "..."}（按行）。
    """
    fields = {}
    for name in ("title", "url", "version"):
        va, vb = getattr(a, name), getattr(b, name)
        fields[name] = {"from": va, "to": vb, "changed": va != vb}

    a_lines = (a.content or "").splitlines()
    b_lines = (b.content or "").splitlines()
    ops: list[dict] = []
    added = 0
    removed = 0
    if a_lines or b_lines:
        matcher = difflib.SequenceMatcher(None, a_lines, b_lines)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                ops.extend({"op": "equal", "text": t} for t in a_lines[i1:i2])
            elif tag == "delete":
                ops.extend({"op": "del", "text": t} for t in a_lines[i1:i2])
                removed += i2 - i1
            elif tag == "insert":
                ops.extend({"op": "add", "text": t} for t in b_lines[j1:j2])
                added += j2 - j1
            else:  # replace：先删后加
                ops.extend({"op": "del", "text": t} for t in a_lines[i1:i2])
                removed += i2 - i1
                ops.extend({"op": "add", "text": t} for t in b_lines[j1:j2])
                added += j2 - j1

    truncated = len(ops) > MAX_DIFF_LINES
    return {
        "fields": fields,
        "content": {
            "changed": (a.content or "") != (b.content or ""),
            "added": added,
            "removed": removed,
            "ops": ops[:MAX_DIFF_LINES],
            "truncated": truncated,
        },
    }


__all__ = [
    "MAX_DIFF_LINES",
    "get_doc_for_project",
    "list_versions",
    "get_version",
    "add_version",
    "diff_versions",
]
