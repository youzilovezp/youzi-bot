"""删掉 requirement_doc_versions：需求文档不再存版本历史

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-12-25

需求文档版本历史整套删掉（界面没人用，正文本来就在飞书 / GitHub）：
登记新版本、版本列表、正文快照、在线预览、版本 diff 一并下线，
`GET/POST .../docs/{doc_id}/versions`、`GET .../versions/{vid}`、`GET .../diff` 三个端点、
`services/doc_versions.py` 与前端 `DocVersionsModal.vue` 同步删除。

文档只留「链接 + 当前版本号」：改链接或版本号就地覆盖 `requirement_docs`，
不再追加快照行（`services/requirements.py::_write_link_doc`）。
验收轮次上的 `test_rounds.doc_version` 仍是一个字符串快照，与本表无关。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c6d7e8f9a0b1"
down_revision: Union[str, Sequence[str], None] = "b5c6d7e8f9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_requirement_doc_versions_doc", table_name="requirement_doc_versions")
    op.drop_table("requirement_doc_versions")


def downgrade() -> None:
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
