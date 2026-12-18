"""add username/password_hash to users + seed default admin

Revision ID: b5c8d1f2a7e4
Revises: a4b7c1e9d2f3
Create Date: 2026-12-18 21:40:00.000000

改动：
1. users 表加 username（唯一）与 password_hash 两列。
   登录方式从「飞书 OAuth + 白名单」扩到「账号密码」（飞书仍可用，
   用于通知接收人映射）。username 为空的用户仍可走飞书 OAuth 登录。
2. 建一个默认管理员 admin/admin。
   密码用 PBKDF2-HMAC-SHA256 派生（services/passwords.py），
   不是明文入库；salt 每次迁移随机。
3. username 上建唯一索引（同时保证大小写不敏感的唯一性靠应用层处理，
   这里存原样，登录时用精确匹配）。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b5c8d1f2a7e4"
down_revision: Union[str, Sequence[str], None] = "a4b7c1e9d2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("username", sa.String(length=64), nullable=True))
    op.add_column(
        "users", sa.Column("password_hash", sa.String(length=256), nullable=True)
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    # 默认管理员：admin/admin（密码哈希入库，不存明文）
    import uuid

    from pmtool.services import passwords as pwd

    op.execute(
        sa.text(
            """
            INSERT INTO users (id, name, username, password_hash, role, active, created_at)
            SELECT :id, :name, :username, :password_hash, 'lead', true, now()
            WHERE NOT EXISTS (SELECT 1 FROM users WHERE username = :username)
            """
        ).bindparams(
            id=str(uuid.uuid4()),
            name="管理员",
            username=DEFAULT_ADMIN_USERNAME,
            password_hash=pwd.hash_password(DEFAULT_ADMIN_PASSWORD),
        )
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        sa.text("DELETE FROM users WHERE username = :username").bindparams(
            username=DEFAULT_ADMIN_USERNAME
        )
    )
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "username")
