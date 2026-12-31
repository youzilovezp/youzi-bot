"""清掉「已发却还挂着失败原因」的脏记录

Revision ID: f1e2d3c4b5a6
Revises: c6d7e8f9a0b1
Create Date: 2027-01-01 01:40:00.000000

notification_outbox.last_error 说的是「这条没发出去」的原因。
早先的 dispatch 在**发送成功**时没清它，于是先失败后成功的记录会变成
「status=已发，last_error 还挂着」—— 页面上自相矛盾（发送记录页的
「失败原因」列给一条已发的记录写着失败原因）。

代码侧已在 dispatch_outbox 里修好（成功且无失败收件人时清空）。
这个迁移把**存量**脏数据也清掉。

只清「已发」且带 last_error 的：
- 「已发」= 这次确实送到了 → 上次的失败原因已无意义
- 「失败」/「已跳过」/「待发」→ last_error 仍是有效信息，不动
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1e2d3c4b5a6"
down_revision: Union[str, Sequence[str], None] = "c6d7e8f9a0b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE notification_outbox SET last_error = NULL "
            "WHERE status = '已发' AND last_error IS NOT NULL"
        )
    )


def downgrade() -> None:
    # 清掉的失败原因找不回来了（那是历史投递细节，不是可推导的数据）。
    # 不回滚 —— 留着它们只会让「已发」记录继续挂着假的失败原因。
    pass
