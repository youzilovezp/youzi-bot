"""角色改成四个（研发/测试/产品/管理员）+ 项目级成员表

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9
Create Date: 2026-12-24 16:30:00.000000

用户口径（2026-12-24）：「没有所谓的『负责人角色』，只有研发、测试、产品、管理员这四个角色」。

改动：
1. `users.role` 的取值从 dev/pm/qa/lead 改成 dev/qa/product/admin。
   存量映射：pm → product（pm 一直就是产品，只是名字没说清）、lead → admin。
2. 新建 `project_members`：项目级成员与项目内角色。
   权限随项目走：项目内的操作看这张表里的角色，而不是只看全局角色。
   建项目时按各人的全局角色自动初始化，管理员之后可以在项目里单独调角色。

为什么要有项目级这张表：
    全局角色只说「你是谁」，项目级角色说「在这个项目里你是什么身份」。
    同一个人在 A 项目是主责研发、在 B 项目是验收人，只有全局角色表达不了。
    没有这张表的话，权限只能全局一刀切 —— 换个项目就换个人，这在小团队里不成立。

约束：
    (project_id, user_id) 唯一 —— 一个人在项目里只有一个角色，不会有两条记录打架。
    project_id / user_id 都是 CASCADE：项目删了成员记录跟着删；人离职删号同理。
"""

from typing import Sequence, Union

import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "b5c6d7e8f9a0"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# 全局角色枚举（与 models.py 的 ck_user_role 一致）
NEW_ROLES = ("dev", "qa", "product", "admin")
# 旧角色 → 新角色
ROLE_MAP = {"pm": "product", "lead": "admin"}


def upgrade() -> None:
    conn = op.get_bind()

    # 1. 先松开旧约束，再改值，最后收紧到新枚举。
    #    顺序不能反：约束还在的时候 UPDATE 到新值会被直接拒。
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_user_role")
    for old, new in ROLE_MAP.items():
        conn.execute(
            sa.text("UPDATE users SET role = :new WHERE role = :old"),
            {"old": old, "new": new},
        )
    op.execute(
        """
        ALTER TABLE users
            ADD CONSTRAINT ck_user_role
            CHECK (role IN ('dev','qa','product','admin'))
        """
    )

    # 2. 项目级成员表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_members (
            id           VARCHAR(36) PRIMARY KEY,
            project_id   VARCHAR(36) NOT NULL
                             REFERENCES projects (id) ON DELETE CASCADE,
            user_id      VARCHAR(36) NOT NULL
                             REFERENCES users (id) ON DELETE CASCADE,
            role         VARCHAR(16)  NOT NULL,
            created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
            CONSTRAINT ck_project_member_role
                CHECK (role IN ('dev','qa','product','admin')),
            CONSTRAINT uq_project_member UNIQUE (project_id, user_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_members_project ON project_members (project_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_members_user ON project_members (user_id)"
    )

    # 3. 存量初始化：每个项目的成员 = 该项目的负责人（projects.pm_id）。
    #    这跟「建项目时自动初始化」是同一条规则，只是补跑存量。
    #
    #    为什么只加负责人、不是所有启用用户：
    #        project_members 的意义是「谁在这个项目里、他是什么身份」。
    #        把所有人加进去，这张表就退化成全局名单，
    #        「是不是这个项目的人」这个判断彻底失效 ——
    #        而权限随项目走正是靠它判断的（assert_can_maintain 看成员表）。
    existing = {
        (pid, uid)
        for pid, uid in conn.execute(
            sa.text("SELECT project_id, user_id FROM project_members")
        ).all()
    }
    owners = conn.execute(
        sa.text(
            """
            SELECT p.id, p.pm_id, u.role
              FROM projects p
              JOIN users u ON u.id = p.pm_id
             WHERE p.pm_id IS NOT NULL AND u.active IS TRUE
            """
        )
    ).all()
    rows = [
        {"id": str(uuid.uuid4()), "pid": pid, "uid": uid, "role": role}
        for pid, uid, role in owners
        if (pid, uid) not in existing
    ]
    if rows:
        conn.execute(
            sa.text(
                """
                INSERT INTO project_members (id, project_id, user_id, role, created_at)
                VALUES (:id, :pid, :uid, :role, now())
                """
            ),
            rows,
        )

    # 4. 被指派的研发如果不在成员表里（老数据里指派过但没进成员表），补进去。
    #    没有这一步，被指派的人在项目里就没有身份，提交验收会被门禁拦掉。
    #    id 在 SQL 侧生成（gen_random_uuid）：用绑定参数的话，
    #    「SELECT :id」会给每一行塞同一个值 —— 多条就撞主键。
    conn.execute(
        sa.text(
            """
            INSERT INTO project_members (id, project_id, user_id, role, created_at)
            SELECT gen_random_uuid()::text, a.project_id, a.dev_id, 'dev', now()
              FROM dev_assignments a
             WHERE NOT EXISTS (
                     SELECT 1 FROM project_members m
                      WHERE m.project_id = a.project_id AND m.user_id = a.dev_id
                   )
            """
        )
    )


def downgrade() -> None:
    conn = op.get_bind()
    op.execute("DROP INDEX IF EXISTS ix_project_members_user")
    op.execute("DROP INDEX IF EXISTS ix_project_members_project")
    op.execute("DROP TABLE IF EXISTS project_members")

    # 回滚角色：product → pm、admin → lead
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_user_role")
    conn.execute(sa.text("UPDATE users SET role = 'pm' WHERE role = 'product'"))
    conn.execute(sa.text("UPDATE users SET role = 'lead' WHERE role = 'admin'"))
    op.execute(
        """
        ALTER TABLE users
            ADD CONSTRAINT ck_user_role
            CHECK (role IN ('dev','pm','qa','lead'))
        """
    )
