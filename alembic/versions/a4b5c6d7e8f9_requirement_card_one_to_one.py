"""需求与卡片一对一（1:1）：一条需求最多一张活跃卡片

Revision ID: a4b5c6d7e8f9
Revises: f3a4b5c6d7e8
Create Date: 2026-12-24 10:30:00.000000

用户口径（2026-12-24）：「需求和卡片是一对一的关系，卡片不再是任务，卡片只是需求的另一种展示形式」。

改动：
1. `follow_ups.requirement_id` 加**部分唯一索引**：
   一条需求最多只能有一张「活跃」卡片（`superseded_by IS NULL`）。
   为什么是部分索引而不是普通 UNIQUE：纠错会写新行并把旧行标作废，
   新旧两行的 requirement_id 相同 —— 普通 UNIQUE 会让纠错直接失败。
   把已作废的行排除在外，纠错链才能正常续上。
2. 存量收敛：一条需求挂了多张活跃卡片的，把**除最新一张以外**的卡片
   各自升格为独立需求（补一条 requirements 行并改挂），不丢任何卡片历史。
3. 需求「已完成」的时间：从它的卡片关闭时间回填（需求已完成 = 卡片已关闭）。

不做的事：
- 不给「没有卡片的历史需求」自动补卡：那会让存量用户的看板突然多出几十张卡片。
  向后保证（新需求自动带卡），存量由需求 Tab 的「生成卡片」按钮补。
- 不动卡片上「无需求」的历史数据（验收打回生成的卡片就是这样）：
  它们继续在看板上流转，只是不参与「按需求算」的统计。
"""

from typing import Sequence, Union

import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "a4b5c6d7e8f9"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # 1. 存量收敛：多张卡的旧需求 → 多余的卡各自升格为独立需求
    #    （必须先做这一步再建唯一索引：索引建在重复数据上会直接报错）
    dup_rows = conn.execute(
        sa.text(
            """
            SELECT requirement_id
              FROM follow_ups
             WHERE superseded_by IS NULL AND requirement_id IS NOT NULL
             GROUP BY requirement_id
            HAVING count(*) > 1
            """
        )
    ).all()

    for (req_id,) in dup_rows:
        cards = conn.execute(
            sa.text(
                """
                SELECT id, title, project_id, detail, severity, status, priority,
                       source, assignee_id, created_at, verified_at, resolved_at
                  FROM follow_ups
                 WHERE requirement_id = :r AND superseded_by IS NULL
                 ORDER BY created_at DESC, id DESC
                """
            ),
            {"r": req_id},
        ).all()
        # cards[0] 是最新的一张 → 留在原需求下；其余每张升格为独立需求
        for card in cards[1:]:
            new_req_id = str(uuid.uuid4())
            done = card.status == "已关闭"
            completed_at = (card.verified_at or card.resolved_at) if done else None
            conn.execute(
                sa.text(
                    """
                    INSERT INTO requirements
                        (id, project_id, title, doc_id, status, created_by, created_at, completed_at)
                    VALUES
                        (:id, :pid, :title, NULL, :status, NULL, :created_at, :completed_at)
                    """
                ),
                {
                    "id": new_req_id,
                    "pid": card.project_id,
                    "title": card.title,
                    "status": "已完成" if done else "进行中",
                    "created_at": card.created_at,
                    "completed_at": completed_at,
                },
            )
            conn.execute(
                sa.text("UPDATE follow_ups SET requirement_id = :nr WHERE id = :cid"),
                {"nr": new_req_id, "cid": card.id},
            )

    # 2. 部分唯一索引：一条需求最多一张活跃卡片
    #    （纠错写的新行与旧行同属一条需求，所以索引只管活跃行）
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_follow_ups_requirement_active
            ON follow_ups (requirement_id)
            WHERE superseded_by IS NULL AND requirement_id IS NOT NULL
        """
    )

    # 3. 需求「已完成」的时间：还没记的，从它唯一那张卡的关闭时间回填
    conn.execute(
        sa.text(
            """
            UPDATE requirements r
               SET completed_at = sub.at
              FROM (
                    SELECT f.requirement_id AS rid,
                           max(COALESCE(f.verified_at, f.resolved_at)) AS at
                      FROM follow_ups f
                     WHERE f.requirement_id IS NOT NULL
                       AND f.superseded_by IS NULL
                       AND f.status = '已关闭'
                       AND COALESCE(f.verified_at, f.resolved_at) IS NOT NULL
                     GROUP BY f.requirement_id
                   ) sub
             WHERE r.id = sub.rid
               AND r.status = '已完成'
               AND r.completed_at IS NULL
            """
        )
    )

    # 4. 外键改成 ON DELETE CASCADE：删需求连带删它那张卡片。
    #
    # 为什么：卡片就是需求的另一种展示，两者是同一个东西的两张皮。
    # 以前是 SET NULL —— 删需求会在看板上留下一张「没有主人的卡片」，
    # 那张卡照样能被流转、被统计，看起来像一条活需求，其实需求已经没了。
    op.execute("ALTER TABLE follow_ups DROP CONSTRAINT IF EXISTS fk_follow_ups_requirement")
    op.execute(
        """
        ALTER TABLE follow_ups
            ADD CONSTRAINT fk_follow_ups_requirement
            FOREIGN KEY (requirement_id) REFERENCES requirements (id) ON DELETE CASCADE
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_follow_ups_requirement_active")
    op.execute("ALTER TABLE follow_ups DROP CONSTRAINT IF EXISTS fk_follow_ups_requirement")
    op.execute(
        """
        ALTER TABLE follow_ups
            ADD CONSTRAINT fk_follow_ups_requirement
            FOREIGN KEY (requirement_id) REFERENCES requirements (id) ON DELETE SET NULL
        """
    )
