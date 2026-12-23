"""独立需求实体：需求挂在项目下，卡片与缺陷都关联需求

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-23 15:05:00.000000

用户口径（2026-12-23）：
  - 不能只有「需求文档」、没有「需求」条目 —— 新建项目还没传文档时缺陷里「无数据」；
  - 看板上的每张卡片定位是「需求下的任务」，卡片关联需求；
  - 需求关联需求文档（可选），需求文档由需求自动带出，不在卡片/缺陷上手动重复选。

迁移步骤（顺序保证外键引用目标已存在）：
1. 建 requirements 表；
2. 回填：把每个项目已有的 requirement_docs 逐篇转成一条需求（doc_id 指回该文档），
   标题沿用文档标题；
3. follow_ups 加 requirement_id（FK → requirements.id，可空，删需求时置空保留卡片）；
4. defects.requirement_id 改指 requirements.id：
   先给存量缺陷按它原来绑定的 requirement_doc 找到对应的需求行并改写 requirement_id，
   再删除旧 FK、建新 FK（ON DELETE CASCADE，与原来一致）并重建索引。
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "d0e1f2a3b4c5"
down_revision: Union[str, Sequence[str], None] = "c9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "requirements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("doc_id", sa.String(length=36), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'进行中'"),
        ),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('进行中','已完成')", name="ck_requirement_status"),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_requirements_project", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["doc_id"], ["requirement_docs.id"], name="fk_requirements_doc", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_requirements_created_by"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_requirements_project", "requirements", ["project_id"])

    bind = op.get_bind()

    # 2. 把已有的每篇需求文档转成一条需求
    docs = bind.execute(
        sa.text("SELECT id, project_id, title FROM requirement_docs ORDER BY updated_at, id")
    ).fetchall()
    doc_to_req: dict[str, str] = {}
    for doc_id, project_id, title in docs:
        rid = str(uuid.uuid4())
        doc_to_req[doc_id] = rid
        bind.execute(
            sa.text(
                "INSERT INTO requirements (id, project_id, title, doc_id, status) "
                "VALUES (:id, :pid, :title, :doc_id, '进行中')"
            ),
            {"id": rid, "pid": project_id, "title": title, "doc_id": doc_id},
        )

    # 3. follow_ups 加 requirement_id 与索引
    op.add_column("follow_ups", sa.Column("requirement_id", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_follow_ups_requirement",
        "follow_ups",
        "requirements",
        ["requirement_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_follow_ups_requirement", "follow_ups", ["requirement_id"])

    # 4. defects.requirement_id：先把存量值换成新的 requirements.id，再换外键（无条件换外键！）
    # 注意：不能因为 doc_to_req 为空就跳过换外键 —— 新库没存量文档时也必须把外键改到 requirements
    insp = sa.inspect(bind)
    for fk in insp.get_foreign_keys("defects"):
        if "requirement_id" in fk.get("constrained_columns", []):
            op.drop_constraint(fk["name"], "defects", type_="foreignkey")
    for old_doc_id, new_req_id in doc_to_req.items():
        bind.execute(
            sa.text(
                "UPDATE defects SET requirement_id = :rid WHERE requirement_id = :did"
            ),
            {"rid": new_req_id, "did": old_doc_id},
        )
    # 防御性清理：理论上旧 FK 在不会有孤儿；若库非约束态出现过孤儿，删除孤儿缺陷避免建 FK 失败
    bind.execute(
        sa.text(
            "DELETE FROM defects WHERE requirement_id NOT IN (SELECT id FROM requirements)"
        )
    )
    op.create_foreign_key(
        "fk_defects_requirement",
        "defects",
        "requirements",
        ["requirement_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    # 回滚：defects.requirement_id 指回需求文档（有 doc_id 的指回 doc_id，无 doc_id 删缺陷）
    insp = sa.inspect(op.get_bind())
    for fk in insp.get_foreign_keys("defects"):
        if "requirement_id" in fk.get("constrained_columns", []):
            op.drop_constraint(fk["name"], "defects", type_="foreignkey")
    op.execute(
        sa.text(
            """
            UPDATE defects d SET requirement_id = r.doc_id
            FROM requirements r
            WHERE d.requirement_id = r.id AND r.doc_id IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            DELETE FROM defects WHERE requirement_id NOT IN (SELECT id FROM requirement_docs)
            """
        )
    )
    op.create_foreign_key(
        "fk_defects_requirement",
        "defects",
        "requirement_docs",
        ["requirement_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_index("ix_follow_ups_requirement", table_name="follow_ups")
    op.drop_constraint("fk_follow_ups_requirement", "follow_ups", type_="foreignkey")
    op.drop_column("follow_ups", "requirement_id")
    op.drop_index("ix_requirements_project", table_name="requirements")
    op.drop_table("requirements")
