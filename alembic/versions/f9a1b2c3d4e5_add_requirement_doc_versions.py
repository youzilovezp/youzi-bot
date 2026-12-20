"""requirement_doc_versions：需求文档版本快照（在线预览 + 版本 diff）。

需求文档正文在外部系统（飞书文档 / GitHub），本系统存索引 + 版本快照。
之前只有 requirement_docs（当前字段），没有版本历史：改版本就覆盖，
旧轮次看不到当时依据的那一版长什么样，也无从对比「这版改了什么」。

迁移要点：
1. 建表（doc_id 外键级联删除）。
2. 回填：已有 requirement_docs 各补一条初始版本快照（标题 / 链接 / 版本号 /
   负责人 / 更新时间照旧），这样老文档一进来就有版本历史起点。

revision id: f9a1b2c3d4e5
Revises: e5f6a7b8c9d0
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f9a1b2c3d4e5"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "requirement_doc_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "doc_id",
            sa.String(36),
            sa.ForeignKey("requirement_docs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.String(64)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("content", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_requirement_doc_versions_doc", "requirement_doc_versions", ["doc_id"]
    )

    # 回填：已有文档各补一条初始版本快照。
    # gen_random_uuid() 是 PG13+ 内置（本机 PG17），不需要扩展。
    op.execute(
        """
        INSERT INTO requirement_doc_versions
            (id, doc_id, version, title, url, created_by, created_at)
        SELECT
            gen_random_uuid()::text, d.id, d.version, d.title, d.url,
            d.owner_id, d.updated_at
        FROM requirement_docs d
        WHERE NOT EXISTS (
            SELECT 1 FROM requirement_doc_versions v WHERE v.doc_id = d.id
        )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_requirement_doc_versions_doc", table_name="requirement_doc_versions")
    op.drop_table("requirement_doc_versions")
