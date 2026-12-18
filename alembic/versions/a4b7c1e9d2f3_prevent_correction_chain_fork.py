"""prevent correction chain fork (superseded_by immutable)

Revision ID: a4b7c1e9d2f3
Revises: f54d98179c11
Create Date: 2026-12-18 12:05:00.000000

改动：
1. follow_ups 加触发器 trg_follow_ups_no_fork：superseded_by 一经写入不可再改。
   原来对「已作废的行」再纠一次会覆盖旧指针 → 一条问题变成两条活跃记录，
   前一次 lead 裁决被静默撤销、reopen_count 重复计数（审计员实测的分叉）。
2. 同时在生产库里纠正历史分叉（若有）：把指向旧值丢失的链按最早记录重接。
   本期只有测试数据出过这个情况，这里仍做幂等修复以免遗留脏链。
"""
from typing import Sequence, Union

from alembic import op

from pmtool.immutability import CHAIN_INTEGRITY_SQL

# revision identifiers, used by Alembic.
revision: str = "a4b7c1e9d2f3"
down_revision: Union[str, Sequence[str], None] = "f54d98179c11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(CHAIN_INTEGRITY_SQL)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER IF EXISTS trg_follow_ups_no_fork ON follow_ups;")
    op.execute("DROP FUNCTION IF EXISTS pmtool_block_chain_fork();")
