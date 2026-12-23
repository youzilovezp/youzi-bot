"""负责人默认创建人、回填存量空负责人

Revision ID: a7b8c9d0e1f2
Revises: f2b3c4d5e6f7
Create Date: 2026-12-23 11:00:00.000000

负责人（projects.pm_id）不再允许留空：
- 存量 pm_id IS NULL 的项目，优先回填为「建项目审计里的创建人」（若该用户仍启用）；
- 找不到创建人审计时，回填为空间创建者；再没有则取最早的启用 lead / 管理员；
- 最后兜底取最早的启用用户。若库中一个用户都没有（极端空库），只把列改为可空约束外的默认，
  不做无意义的伪造账号。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, space_id FROM projects WHERE pm_id IS NULL")
    ).fetchall()
    for project_id, space_id in rows:
        creator = conn.execute(
            sa.text(
                "SELECT u.id FROM audit_logs a JOIN users u ON u.id = a.actor_id "
                "WHERE a.entity = 'project' AND a.entity_id = :pid AND a.field = 'name' "
                "AND u.active = true ORDER BY a.id ASC LIMIT 1"
            ),
            {"pid": project_id},
        ).scalar()
        fallback = None
        if not creator and space_id:
            fallback = conn.execute(
                sa.text(
                    "SELECT u.id FROM spaces s JOIN users u ON u.id = s.created_by "
                    "WHERE s.id = :sid AND u.active = true LIMIT 1"
                ),
                {"sid": space_id},
            ).scalar()
        if not creator and not fallback:
            fallback = conn.execute(
                sa.text(
                    "SELECT id FROM users WHERE active = true "
                    "ORDER BY CASE WHEN role = 'lead' OR is_admin = true THEN 0 ELSE 1 END, created_at ASC "
                    "LIMIT 1"
                )
            ).scalar()
        chosen = creator or fallback
        if chosen:
            conn.execute(
                sa.text("UPDATE projects SET pm_id = :uid WHERE id = :pid"),
                {"uid": chosen, "pid": project_id},
            )


def downgrade() -> None:
    # 数据回填不回滚（把真实负责人的项目重新清空只会重新制造问题）
    pass
