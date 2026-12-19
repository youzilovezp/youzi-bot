"""follow_ups 加业务短码 code（"BUG 001"）。

为什么加：卡片标识行那个位置的编号之前是「工单 id 前 8 位」，
够短够唯一，但不承载业务含义——看编号猜不出工单来自哪条线。
画布里那位置是 "ENA 14"，前缀带含义。

短码格式：来源前缀 + 空格 + 三位序号，序号按前缀分别递增
（BUG 001 与 OPS 012 各走各的流水）。

迁移要点：
1. 先加**可空**列——已有数据没有短码，直接加 NOT NULL 会失败
2. 按来源分组回填：同一来源内按创建时间排序依次发号
3. 回填完再加 NOT NULL + 唯一约束

revision id: e5f6a7b8c9d0
Revises: d8e3f4a5b6c7
Create Date: 2026-12-19
"""

from __future__ import annotations

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d8e3f4a5b6c7"
branch_labels = None
depends_on = None

# 来源 → 前缀。与 services/follow_up_codes.py 的 SOURCE_PREFIX 一致。
SOURCE_PREFIX = {
    "验收打回": "BUG",
    "日常": "TSK",
    "线上": "OPS",
    "客户": "REQ",
}
FALLBACK_PREFIX = "TSK"


def upgrade() -> None:
    op.execute("ALTER TABLE follow_ups ADD COLUMN IF NOT EXISTS code VARCHAR(12)")

    # 回填：按来源分组，组内按创建时间排序发号。
    # 用 row_number() 一条语句搞定——分组 + 序号连续，且与 Python 侧
    # reserve_codes 的「按前缀分别递增」语义一致。
    op.execute(
        """
        WITH numbered AS (
            SELECT
                id,
                CASE source
                    WHEN '验收打回' THEN 'BUG'
                    WHEN '线上'     THEN 'OPS'
                    WHEN '客户'     THEN 'REQ'
                    ELSE 'TSK'
                END AS prefix,
                row_number() OVER (
                    PARTITION BY source
                    ORDER BY created_at, id
                ) AS seq
            FROM follow_ups
            WHERE code IS NULL
        )
        UPDATE follow_ups f
        SET code = numbered.prefix || ' ' || lpad(numbered.seq::text, 3, '0')
        FROM numbered
        WHERE f.id = numbered.id
        """
    )

    # 仍有 NULL 的行（理论上不会有：source 有 CHECK 约束，总能落到某个前缀）。
    # row_number() 不能直接出现在 UPDATE 的 SET 里，要包一层子查询。
    op.execute(
        """
        WITH numbered AS (
            SELECT
                id,
                row_number() OVER (ORDER BY created_at, id) AS seq
            FROM follow_ups
            WHERE code IS NULL
        )
        UPDATE follow_ups f
        SET code = 'TSK ' || lpad(numbered.seq::text, 3, '0')
        FROM numbered
        WHERE f.id = numbered.id
        """
    )

    op.execute("ALTER TABLE follow_ups ALTER COLUMN code SET NOT NULL")
    op.execute(
        "ALTER TABLE follow_ups ADD CONSTRAINT uq_follow_ups_code UNIQUE (code)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE follow_ups DROP CONSTRAINT IF EXISTS uq_follow_ups_code"
    )
    op.execute("ALTER TABLE follow_ups DROP COLUMN IF EXISTS code")
