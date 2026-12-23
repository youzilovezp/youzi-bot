"""看板与表格一对一：boards.table_id 唯一约束 + board_tables 表

Revision ID: f2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-24 10:20:00.000000

三对一对一：
- 项目 1:1 看板：boards.project_id 唯一（上一版已有）
- 看板 1:1 表格：boards.table_id 唯一（本次新增，FK → board_tables.id）
- 项目 1:1 表格：由前两个唯一约束推出（同一 table_id 在 boards 里最多出现一次，
  而每行又绑定一个唯一的 project_id，所以一个 table_id 只属于一个项目）

迁移回填：给每张已有看板配一张独立的表格行并写入 boards.table_id；
有项目缺看板的顺手补齐（幂等）。
"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "f2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "board_tables",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "group_by",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'status'"),
        ),
        sa.Column(
            "sort_by",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'default'"),
        ),
        sa.Column(
            "compact",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("fields", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "group_by IN ('status', 'none')", name="ck_board_table_group_by"
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.add_column("boards", sa.Column("table_id", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_boards_table",
        "boards",
        "board_tables",
        ["table_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint("uq_boards_table", "boards", ["table_id"])

    bind = op.get_bind()
    # 1. 给每张还没配表格的看板各建一张表格（一对一：一板一表）
    rows = bind.execute(
        sa.text("SELECT id FROM boards WHERE table_id IS NULL")
    ).fetchall()
    for (board_id,) in rows:
        tid = str(uuid.uuid4())
        bind.execute(
            sa.text("INSERT INTO board_tables (id) VALUES (:id)"), {"id": tid}
        )
        bind.execute(
            sa.text("UPDATE boards SET table_id = :tid WHERE id = :bid"),
            {"tid": tid, "bid": board_id},
        )

    # 2. 有项目但缺看板行的（极少见，直接 SQL 插的）：补齐看板 + 表格，保持三对 1:1
    missing_projects = bind.execute(
        sa.text(
            "SELECT p.id FROM projects p LEFT JOIN boards b ON b.project_id = p.id "
            "WHERE b.id IS NULL"
        )
    ).fetchall()
    for (pid,) in missing_projects:
        tid = str(uuid.uuid4())
        bid = str(uuid.uuid4())
        bind.execute(
            sa.text("INSERT INTO board_tables (id) VALUES (:id)"), {"id": tid}
        )
        bind.execute(
            sa.text(
                "INSERT INTO boards (id, project_id, table_id) "
                "VALUES (:bid, :pid, :tid)"
            ),
            {"bid": bid, "pid": pid, "tid": tid},
        )


def downgrade() -> None:
    op.drop_constraint("uq_boards_table", "boards", type_="unique")
    op.drop_constraint("fk_boards_table", "boards", type_="foreignkey")
    op.drop_column("boards", "table_id")
    op.drop_table("board_tables")
