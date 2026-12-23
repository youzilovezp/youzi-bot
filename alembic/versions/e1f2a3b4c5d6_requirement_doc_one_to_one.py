"""需求与需求文档一对一（1:1）约束与存量归属收敛

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-23 15:40:00.000000

用户口径（2026-12-23）：
  - 「需求、需求文档一对一关系」：需求文档是需求自带的字段，不再单独维护一个文档池再去关联。

本迁移做三件事：
1. 把库中还没有对应需求的游离 requirement_docs（例如老「需求文档」Tab 单独上传的文档）
   逐篇补建一条 requirements（title 取文档标题，doc_id 指回该文档），保证没有无主文档；
2. 给 requirements.doc_id 加 UNIQUE 约束：一份需求文档最多只能属于一条需求；
   配合「一条需求只有 doc_id 一列」，严格保证 需求 : 需求文档 = 1 : 1；
3. 把 requirements.doc_id 的外键 ondelete 从 SET NULL 改为 CASCADE：
   删除需求时连带删除它专属的那份文档与版本快照（不留游离文档）。
   注意 follow_ups.requirement_id 保持 SET NULL（删需求时卡片仍保留，只解除挂接）。
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, Sequence[str], None] = "d0e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    # 1. 给未被任何需求引用的文档补建对应的需求条目（同一文档只补一次）
    orphan_docs = bind.execute(
        sa.text(
            "SELECT id, project_id, title, updated_at FROM requirement_docs "
            "WHERE id NOT IN (SELECT doc_id FROM requirements WHERE doc_id IS NOT NULL) "
            "ORDER BY updated_at, id"
        )
    ).fetchall()
    for doc_id, project_id, title, updated_at in orphan_docs:
        bind.execute(
            sa.text(
                "INSERT INTO requirements (id, project_id, title, doc_id, status, created_at) "
                "VALUES (:id, :pid, :title, :doc_id, '进行中', COALESCE(:ts, now()))"
            ),
            {"id": str(uuid.uuid4()), "pid": project_id, "title": title, "doc_id": doc_id, "ts": updated_at},
        )

    # 2. doc_id UNIQUE 约束
    insp = sa.inspect(bind)
    existing_uq = {u.get("name") for u in insp.get_unique_constraints("requirements")}
    if "uq_requirements_doc" not in existing_uq:
        op.create_unique_constraint("uq_requirements_doc", "requirements", ["doc_id"])

    # 3. 外键 ondelete: SET NULL -> CASCADE（删除需求时清理它自己的那份文档）
    insp = sa.inspect(bind)
    for fk in insp.get_foreign_keys("requirements"):
        if fk.get("constrained_columns") == ["doc_id"]:
            op.drop_constraint(fk["name"], "requirements", type_="foreignkey")
    op.create_foreign_key(
        "fk_requirements_doc",
        "requirements",
        "requirement_docs",
        ["doc_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for fk in insp.get_foreign_keys("requirements"):
        if fk.get("constrained_columns") == ["doc_id"]:
            op.drop_constraint(fk["name"], "requirements", type_="foreignkey")
    op.create_foreign_key(
        "fk_requirements_doc",
        "requirements",
        "requirement_docs",
        ["doc_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("uq_requirements_doc", "requirements", type_="unique")
