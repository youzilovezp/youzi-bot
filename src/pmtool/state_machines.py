"""三个状态机的转移表与守卫。

设计要点（对应 docs/01-solution-v2.md 3.2）：
- 状态机只做「合法转移」的判定，业务规则（谁能做什么）不在这里。
- 终态不可逆：test_round 的「通过/打回」是终态，重测必须开新轮。
- 所有转移必须经命令接口（services/commands.py），禁止在 handler 里散落 if。
"""

from __future__ import annotations

import statemachine


class IllegalTransition(Exception):
    """非法状态转移。API 层转成 409。"""


# ---------------------------------------------------------------------------
# test_round：待验收 -> 通过 | 打回（都是终态，不可逆）
# ---------------------------------------------------------------------------
def round_can_transition(current: str, target: str) -> bool:
    """验收轮次：只能从「待验收」流转，且只能到两个终态之一。"""
    return current == "待验收" and target in ("通过", "打回")


# ---------------------------------------------------------------------------
# follow_up：待处理 -> 处理中 -> 待确认 -> 已关闭；待确认 -> 处理中（复验不通过）
# ---------------------------------------------------------------------------
FOLLOW_UP_TRANSITIONS: dict[str, set[str]] = {
    "待处理": {"处理中"},
    "处理中": {"待确认"},
    "待确认": {"已关闭", "处理中"},  # 已关闭=复验通过；处理中=复验不通过
    "已关闭": set(),               # 终态
}


def follow_up_can_transition(current: str, target: str) -> bool:
    return target in FOLLOW_UP_TRANSITIONS.get(current, set())


# ---------------------------------------------------------------------------
# milestone：未开始 -> 进行中 -> 已完成 | 已延期
# ---------------------------------------------------------------------------
MILESTONE_TRANSITIONS: dict[str, set[str]] = {
    "未开始": {"进行中"},
    "进行中": {"已完成", "已延期"},
    "已延期": {"进行中", "已完成"},
    "已完成": set(),  # 终态
}


def milestone_can_transition(current: str, target: str) -> bool:
    return target in MILESTONE_TRANSITIONS.get(current, set())


__all__ = [
    "IllegalTransition",
    "round_can_transition",
    "follow_up_can_transition",
    "FOLLOW_UP_TRANSITIONS",
    "milestone_can_transition",
    "MILESTONE_TRANSITIONS",
]
