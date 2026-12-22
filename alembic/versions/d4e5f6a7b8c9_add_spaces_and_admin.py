"""加空间与管理员标记：看板归属空间、看板状态、任何角色可设为管理员

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-23 15:00:00.000000

复刻板栗看板的「概览设置」与「我的团队（空间管理）」：

- users.is_admin：管理员标记独立于角色 —— 任何角色成员都可以被设为管理员
  （role='lead' 本来就能管人员，继续按管理员对待，不用回填）。
- spaces / space_members：空间（板栗里叫团队）与它的成员；创建者记在
  spaces.created_by，看板的「负责人」由空间创建者关联。
- projects.space_id：「所属空间」（界面字段原叫「所属团队及分组」，改名）。
- projects.board_status：看板状态四档（暂无状态 / 正常进度 / 存在风险 /
  偏离进度）。它和「项目阶段」是两回事：阶段由轮次派生、不可手工写；
  看板状态是负责人的一句人工表态，不参与任何口径计算。

迁移会把已有的项目收进一个「默认空间」（创建者取最早的 lead），
否则老看板升级完打开概览全是「未归属空间」。空库（测试库）上什么都不发生。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.create_table(
        "spaces",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_spaces_created_by"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_space_name"),
    )

    op.create_table(
        "space_members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("space_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["space_id"], ["spaces.id"], name="fk_space_members_space", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_space_members_user"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("space_id", "user_id", name="uq_space_member"),
    )
    op.create_index("ix_space_member_space", "space_members", ["space_id"])

    op.add_column(
        "projects",
        sa.Column("space_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_projects_space",
        "projects",
        "spaces",
        ["space_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_projects_space", "projects", ["space_id"])

    op.add_column(
        "projects",
        sa.Column(
            "board_status",
            sa.String(length=16),
            nullable=False,
            server_default="暂无状态",
        ),
    )

    # 已有项目收进「默认空间」：不改老看板看到的负责人，只补一个归属
    bind = op.get_bind()
    creator_id = bind.execute(
        sa.text(
            "SELECT id FROM users WHERE role = 'lead' ORDER BY created_at NULLS LAST, id LIMIT 1"
        )
    ).scalar()
    project_count = bind.execute(sa.text("SELECT count(*) FROM projects")).scalar()
    if creator_id and project_count:
        import uuid

        space_id = str(uuid.uuid4())
        bind.execute(
            sa.text(
                "INSERT INTO spaces (id, name, created_by) VALUES (:id, :name, :by)"
            ),
            {"id": space_id, "name": "默认空间", "by": creator_id},
        )
        bind.execute(
            sa.text(
                "INSERT INTO space_members (id, space_id, user_id) VALUES (:mid, :sid, :uid)"
            ),
            {"mid": str(uuid.uuid4()), "sid": space_id, "uid": creator_id},
        )
        bind.execute(
            sa.text("UPDATE projects SET space_id = :sid WHERE space_id IS NULL"),
            {"sid": space_id},
        )


def downgrade() -> None:
    op.drop_index("ix_projects_space", table_name="projects")
    op.drop_constraint("fk_projects_space", "projects", type_="foreignkey")
    op.drop_column("projects", "board_status")
    op.drop_column("projects", "space_id")
    op.drop_index("ix_space_member_space", table_name="space_members")
    op.drop_table("space_members")
    op.drop_table("spaces")
    op.drop_column("users", "is_admin")
