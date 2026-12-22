"""首次部署初始化四个默认账号（admin / sunhuaxiu / zhaoyuchun / xiaoquer）

Revision ID: e7f8a9b0c1d2
Revises: d4e5f6a7b8c9
Create Date: 2026-12-24 20:00:00.000000

用户口径（2026-12-24）：新环境第一部署时只初始化这四个可登录账号，密码都是 admin：

    账号        角色     说明
    admin       lead     管理员
    sunhuaxiu   pm       产品
    zhaoyuchun  qa       测试
    xiaoquer    dev      研发

为什么写在迁移里：`backend.Dockerfile` 的启动命令是 `alembic upgrade head && python -m pmtool`，
首次部署跑一次迁移就把账号建好；alembic 只会在该库上应用一次，天然满足「只初始化一次」。
每条 INSERT 另外带 `WHERE NOT EXISTS (... username = ...)`，就算库是老的（admin 早就由
b5c8d1f2a7e4 建过）或手工重跑也不会造第二份，更不会覆盖已经改过密码的账号。

除 admin 外的三人不是管理员（is_admin 默认 false，role 分别是 pm / qa / dev）。
密码用 PBKDF2-HMAC-SHA256 哈希入库（services/passwords.py），不存明文。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e7f8a9b0c1d2"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_PASSWORD = "admin"

# (username, name, role)
DEFAULT_ACCOUNTS: tuple[tuple[str, str, str], ...] = (
    ("admin", "管理员", "lead"),
    ("sunhuaxiu", "sunhuaxiu", "pm"),
    ("zhaoyuchun", "zhaoyuchun", "qa"),
    ("xiaoquer", "xiaoquer", "dev"),
)


def upgrade() -> None:
    import uuid

    from pmtool.services import passwords as pwd

    for username, name, role in DEFAULT_ACCOUNTS:
        # admin 在更早的迁移 b5c8d1f2a7e4 里已经建过：这里带 NOT EXISTS 兜底，
        # 老库不重复建、不改已有行（用户改过的密码保持原样）。
        op.execute(
            sa.text(
                """
                INSERT INTO users (id, name, username, password_hash, role, active, created_at)
                SELECT :id, :name, :username, :password_hash, :role, true, now()
                WHERE NOT EXISTS (SELECT 1 FROM users WHERE username = :username)
                """
            ).bindparams(
                id=str(uuid.uuid4()),
                name=name,
                username=username,
                password_hash=pwd.hash_password(DEFAULT_PASSWORD),
                role=role,
            )
        )


def downgrade() -> None:
    # 只删本迁移负责的三个账号；admin 是 b5c8d1f2a7e4 建的，留给那条迁移管。
    for username in ("sunhuaxiu", "zhaoyuchun", "xiaoquer"):
        op.execute(
            sa.text("DELETE FROM users WHERE username = :username").bindparams(
                username=username
            )
        )
