"""孙华袖默认绑定飞书 open_id

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-23 12:55:00.000000

用户口径（2026-12-23）：把孙华袖（sunhuaxiu）的飞书 open_id 默认初始化上去，
人员管理页一打开就是「已绑定」，收到指派通知直接发飞书私聊，不用管理员再去「改信息」里手工填。

open_id：ou_6d68f4dfa2431c75d3322242f2ca81db（2026-12-19 建 pm 孙华袖 账号时绑定并用于私聊投递的 open_id）。

约束：
- 只在 sunhuaxiu 的 feishu_open_id 为空时写入，绝不覆盖已经绑定过的其他值；
- 若该 open_id 已经被库中**其他用户**占用（users.feishu_open_id 有唯一约束），
  不强写、不报错卡死部署，只保留原样（避免部署失败）；
- 不改 users.name（成员下拉与页面按名字展示的地方保持原样，用户要改姓名可在「改信息」里改）。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b8c9d0e1f2a3"
down_revision: Union[str, Sequence[str], None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SUNHUAIXIU_USERNAME = "sunhuaxiu"
SUNHUAIXIU_OPEN_ID = "ou_6d68f4dfa2431c75d3322242f2ca81db"


def upgrade() -> None:
    conn = op.get_bind()
    row = conn.execute(
        sa.text(
            "SELECT id, feishu_open_id FROM users WHERE username = :u"
        ),
        {"u": SUNHUAIXIU_USERNAME},
    ).first()
    if row is None:
        return
    uid, old_oid = row

    # 已经绑定过别的 open_id：不覆盖
    if old_oid:
        return

    # open_id 被其他用户占用时避免撞唯一约束（users.feishu_open_id 唯一）
    taken = conn.execute(
        sa.text(
            "SELECT 1 FROM users WHERE feishu_open_id = :oid AND id <> :id"
        ),
        {"oid": SUNHUAIXIU_OPEN_ID, "id": uid},
    ).first()
    if taken is not None:
        return

    conn.execute(
        sa.text("UPDATE users SET feishu_open_id = :oid WHERE id = :id"),
        {"oid": SUNHUAIXIU_OPEN_ID, "id": uid},
    )


def downgrade() -> None:
    # 只回滚这次默认写入的绑定（如果当前值仍是这个默认 open_id）；
    # 名字不强行改回英文（避免覆盖用户有意保留的中文名）。
    op.execute(
        sa.text(
            """
            UPDATE users SET feishu_open_id = NULL
            WHERE username = :u AND feishu_open_id = :oid
            """
        ).bindparams(u=SUNHUAIXIU_USERNAME, oid=SUNHUAIXIU_OPEN_ID)
    )
