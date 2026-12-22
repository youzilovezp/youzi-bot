"""requirement_docs 加文件列：需求文档可以上传文件，不只贴链接

Revision ID: a1b2c3d4e5f6
Revises: f9a1b2c3d4e5
Create Date: 2026-12-22 17:10:00.000000

改动：requirement_docs 加 file_name / file_content_type / file_size / file_content。
贴链接的文档这四列为 NULL；上传的文档把字节存进 file_content（bytea），
url 指向 /api/projects/{pid}/docs/{doc_id}/file。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "f9a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("requirement_docs", sa.Column("file_name", sa.String(length=255), nullable=True))
    op.add_column(
        "requirement_docs", sa.Column("file_content_type", sa.String(length=128), nullable=True)
    )
    op.add_column("requirement_docs", sa.Column("file_size", sa.Integer(), nullable=True))
    op.add_column("requirement_docs", sa.Column("file_content", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    for col in ("file_content", "file_size", "file_content_type", "file_name"):
        op.drop_column("requirement_docs", col)
