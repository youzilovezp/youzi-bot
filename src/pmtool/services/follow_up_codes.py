"""工单业务短码：前缀（来源）+ 空格 + 三位序号，如 "BUG 001"。

为什么要有短码：卡片标识行那个位置的编号之前是「工单 id 前 8 位」——
够短够唯一，但**不承载业务含义**（看不出工单来自哪条线）。
画布里那位置是 "ENA 14"（前缀 + 空格 + 数字），前缀带含义。

格式与画布一致：前缀 + 空格 + 数字，前缀 3 字符（长度一致，卡片 meta 行
的编号列宽不会因为前缀长短跳动）。

前缀按来源分（来源是工单唯一的「这条线」属性）：
    验收打回 → BUG   日常 → TSK   线上 → OPS   客户 → REQ

序号按前缀分别递增：BUG 001 与 OPS 012 各走各的流水，
「这是第 3 个线上问题」这种话能直接说出口。

批量分配：一次打回命令会写 n 条 follow_up，同一事务内必须拿到连续的
不重复序号，所以这里一次预留一个区间，而不是每条都去查最大值
（每条都查的话，同一批会拿到同一个号，撞唯一约束）。
"""

from __future__ import annotations

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from pmtool.models import FollowUp

# 来源 → 前缀。3 字符，且任意两个都不是另一个的前缀（避免 BUG 与 BUGX 混淆）。
SOURCE_PREFIX: dict[str, str] = {
    "验收打回": "BUG",
    "日常": "TSK",
    "线上": "OPS",
    "客户": "REQ",
}

# 未知来源的兜底前缀（来源有 CHECK 约束，理论上进不来）
FALLBACK_PREFIX = "TSK"

# 序号宽度：三位。画布用两位（"ENA 14"），三位能到 999，
# 且前导零保证「BUG 001」与「BUG 011」等宽。
CODE_WIDTH = 3


def prefix_for(source: str | None) -> str:
    """来源 → 前缀。未知来源归到「日常」那条线。"""
    return SOURCE_PREFIX.get(source or "", FALLBACK_PREFIX)


def format_code(prefix: str, seq: int) -> str:
    """拼成 "BUG 001"。序号超过 999 时不截断（宁可变长也不撞号）。"""
    return f"{prefix} {seq:0{CODE_WIDTH}d}"


def reserve_codes(session, source: str | None, count: int) -> list[str]:
    """为同一来源预留 count 个连续短码。

    返回的短码在同一事务内互不重复；调用方把它们逐条分配给新记录。

    session 可以是 Session 或 Connection——before_insert 钩子给的是 Connection，
    两者都有 execute()。

    为什么一次预留而不是每条查一次最大值：一次打回命令写 n 条，
    逐条查会让同一批拿到同一个号。这里查一次当前最大值，
    然后连续发号。事务内同一批不会撞号；两个并发事务理论上会撞，
    靠 code 上的唯一约束兜底（撞了就是事务失败，不静默写重号）。
    """
    if count <= 0:
        return []
    prefix = prefix_for(source)
    # 查该前缀下已用的最大序号。
    # 注意不能用字符串 max()：短码是定长零填充的，但超过 999 后长度会变，
    # "BUG 1000" 与 "BUG 999" 的字典序是 "1000" < "999"（'1' < '9'），
    # 字符串 max 会取到 "BUG 999"，于是重复发号。
    # 所以把尾部数字抽出来按整数比。
    used = (
        session.execute(
            select(
                func.max(
                    cast(func.substring(FollowUp.code, 5), Integer)
                )
            ).where(FollowUp.code.like(f"{prefix} %"))
        )
        .scalar()
    )
    start = int(used) if used else 0
    return [format_code(prefix, start + i + 1) for i in range(count)]
