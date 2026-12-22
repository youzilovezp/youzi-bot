"""加缺陷管理与项目 1:1 看板

Revision ID: f1a2b3c4d5e6
Revises: e7f8a9b0c1d2
Create Date: 2026-12-24 20:40:00.000000

层级关系：
- 空间 1:N 项目：`projects.space_id`（已有）
- 项目 1:N 需求：`requirement_docs.project_id`（已有）
- 需求 1:N 缺陷：新表 `defects.requirement_id` → `requirement_docs.id`
- 项目 1:1 看板：新表 `boards.project_id` 唯一约束；给已有项目回填一块看板
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e7f8a9b0c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "boards",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_boards_project", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", name="uq_boards_project"),
    )

    op.create_table(
        "defects",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column(
            "severity",
            sa.String(length=8),
            nullable=False,
            server_default=sa.text("'P2'"),
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'待处理'"),
        ),
        sa.Column("assignee_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "severity IN ('P0','P1','P2','P3')", name="ck_defect_severity"
        ),
        sa.CheckConstraint(
            "status IN ('待处理','处理中','已关闭')", name="ck_defect_status"
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirement_docs.id"],
            name="fk_defects_requirement",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assignee_id"], ["users.id"], name="fk_defects_assignee"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_defects_created_by"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_defects_requirement", "defects", ["requirement_id"])
    op.create_index("ix_defects_assignee", "defects", ["assignee_id"])

    # 已有项目回填一块看板（项目 1:1 看板）
    import uuid

    bind = op.get_bind()
    project_ids = [r[0] for r in bind.execute(sa.text("SELECT id FROM projects")).fetchall()]
    for pid in project_ids:
        bind.execute(
            sa.text("INSERT INTO boards (id, project_id) VALUES (:id, :pid)"),
            {"id": str(uuid.uuid4()), "pid": pid},
        )


def downgrade() -> None:
    op.drop_index("ix_defects_assignee", table_name="defects")
    op.drop_index("ix_defects_requirement", table_name="defects")
    op.drop_table("defects")
    op.drop_table("boards")
