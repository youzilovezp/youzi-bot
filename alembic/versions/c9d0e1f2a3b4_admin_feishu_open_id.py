"""默认飞书 open_id 初始化到 admin 账号（替代原先绑在 sunhuaxiu 上）

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-12-23 14:25:00.000000

用户口径（2026-12-23）：默认 open_id `ou_6d68f4dfa2431c75d3322242f2ca81db` 放到 admin 账号关联，
初始化的时候就绑给 admin（上一条迁移 b8c9d0e1f2a3 误绑到了 sunhuaxiu）。

为什么另加一条迁移而不是改 b8c9d0e1f2a3：
- 已发布并在各库跑过的迁移不能改内容（alembic 只在版本号变化时执行，改老迁移对老库不生效）；
- 新库 upgrade head 会先跑 b8c9d0e1f2a3（若 sunhuaxiu 为空会写入默认 open_id），紧接着本迁移把结果收敛到 admin；
- 老库已跑过 b8c9d0e1f2a3 的，本迁移会把 sunhuaxiu 名下的「这个默认 open_id」挪给 admin。

保护规则（不破坏用户手工绑定）：
- admin 已绑定其它 open_id 时：不覆盖 admin；sunhuaxiu 名下的默认 open_id 是否清理由占用情况决定
  —— 若 admin 绑的是别的值，sunhuaxiu 的绑定保持原样（那是 sunhuaxiu 已生效的绑定，不越权清空）；
- admin 未绑定（NULL）或已经是这个默认 open_id 时：若默认 open_id 在 sunhuaxiu 名下或暂无人占用，统一挂到 admin 名下；
- 若默认 open_id 被除 admin / sunhuaxiu 之外的其它账号占用（用户手工绑给了别人），不抢占、不撞唯一约束。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c9d0e1f2a3b4"
down_revision: Union[str, Sequence[str], None] = "b8c9d0e1f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADMIN_USERNAME = "admin"
PREVIOUS_USERNAME = "sunhuaxiu"
DEFAULT_OPEN_ID = "ou_6d68f4dfa2431c75d3322242f2ca81db"


def upgrade() -> None:
    conn = op.get_bind()
    admin_row = conn.execute(
        sa.text("SELECT id, feishu_open_id FROM users WHERE username = :u"),
        {"u": ADMIN_USERNAME},
    ).first()
    if admin_row is None:
        return
    admin_id, admin_oid = admin_row
    # admin 已绑了别的飞书账号：尊重现有绑定，不动
    if admin_oid and admin_oid != DEFAULT_OPEN_ID:
        return

    prev_row = conn.execute(
        sa.text("SELECT id, feishu_open_id FROM users WHERE username = :u"),
        {"u": PREVIOUS_USERNAME},
    ).first()
    # 默认 open_id 若挂在旧默认账号（sunhuaxiu）名下，先释放（唯一约束）
    if prev_row is not None and prev_row[1] == DEFAULT_OPEN_ID:
        conn.execute(
            sa.text("UPDATE users SET feishu_open_id = NULL WHERE id = :id"),
            {"id": prev_row[0]},
        )

    if admin_oid == DEFAULT_OPEN_ID:
        return

    # 检查是否还有其他人占用这个默认 open_id（用户手工绑给第三人的情况不抢占）
    occupied = conn.execute(
        sa.text("SELECT 1 FROM users WHERE feishu_open_id = :oid AND id <> :aid LIMIT 1"),
        {"oid": DEFAULT_OPEN_ID, "aid": admin_id},
    ).first()
    if occupied is not None:
        return

    conn.execute(
        sa.text("UPDATE users SET feishu_open_id = :oid WHERE id = :id"),
        {"oid": DEFAULT_OPEN_ID, "id": admin_id},
    )


def downgrade() -> None:
    conn = op.get_bind()
    # 回退到上一条迁移的状态：默认 open_id 挂回 sunhuaxiu（仅当该 open_id 当前由 admin 持有且 sunhuaxiu 为空）
    admin_row = conn.execute(
        sa.text("SELECT id, feishu_open_id FROM users WHERE username = :u"),
        {"u": ADMIN_USERNAME},
    ).first()
    if admin_row is None or admin_row[1] != DEFAULT_OPEN_ID:
        return
    conn.execute(
        sa.text("UPDATE users SET feishu_open_id = NULL WHERE id = :id"),
        {"id": admin_row[0]},
    )
    prev_row = conn.execute(
        sa.text("SELECT id, feishu_open_id FROM users WHERE username = :u"),
        {"u": PREVIOUS_USERNAME},
    ).first()
    if prev_row is not None and not prev_row[1]:
        conn.execute(
            sa.text("UPDATE users SET feishu_open_id = :oid WHERE id = :id"),
            {"oid": DEFAULT_OPEN_ID, "id": prev_row[0]},
        )
