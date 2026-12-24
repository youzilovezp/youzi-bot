"""需求完成时间 completed_at（需求统计「处理时长」的输入）+ 纠错链继承需求归属

Revision ID: f3a4b5c6d7e8
Revises: e1f2a3b4c5d6
Create Date: 2026-12-23 18:05:00.000000

用户口径（2026-12-23）：度量页要单独有一块「需求统计」——研发处理需求的时长、
测试打回次数/率、打回问题数/均值；快速跟进（工单）统计不能和它混在一起。

「处理时长 = 需求完成时间 − 创建时间」需要知道需求是哪一刻被标成「已完成」的。
requirements 原来只有 created_at，status 改成「已完成」的时刻只在 audit_logs 里，
所以：

1. 给 requirements 加 completed_at（timezone-aware，可空；只有状态是「已完成」时才有值）；
2. 回填存量已完成的需求：从 audit_logs 找它最后一次被改成「已完成」的时间；
3. 顺带修一条纠错链的漏拷：supersede_follow_up 之前没把 requirement_id 拷给新行，
   纠错后工单就「不属于」原需求了（需求统计会漏数）。这里把存量新行的归属补回去。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "requirements",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    conn = op.get_bind()
    # 存量已完成需求：从审计里捞「改成已完成」的最后一次时间
    conn.execute(
        sa.text(
            """
            UPDATE requirements r
               SET completed_at = sub.at
              FROM (
                    SELECT entity_id, MAX(at) AS at
                      FROM audit_logs
                     WHERE entity = 'requirement'
                       AND field = 'status'
                       AND new_value = '已完成'
                     GROUP BY entity_id
                   ) sub
             WHERE r.id = sub.entity_id
               AND r.status = '已完成'
               AND r.completed_at IS NULL
            """
        )
    )
    # 纠错链：被取代的新行继承旧行的 requirement_id（之前 supersede_follow_up 漏拷）
    conn.execute(
        sa.text(
            """
            UPDATE follow_ups f
               SET requirement_id = o.requirement_id
              FROM follow_ups o
             WHERE f.supersedes_id = o.id
               AND f.requirement_id IS NULL
               AND o.requirement_id IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_column("requirements", "completed_at")
