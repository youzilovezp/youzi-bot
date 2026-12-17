"""三个状态机的转移表与守卫（用 python-statemachine 声明）。

设计要点（对应 docs/01-solution-v2.md 3.2）：
- 状态机只做「合法转移」的判定，业务规则（谁能做什么）不在这里。
- 终态不可逆：test_round 的「通过/打回」是终态，重测必须开新轮。
- 所有转移必须经命令接口（services/commands.py），禁止在 handler 里散落 if。

实现说明：状态与转移**用 `statemachine.StateMachine` 声明**（不是手写 if/dict），
对外仍暴露 `*_can_transition()` 纯函数形式，方便命令层与测试直接调用。
"""

from __future__ import annotations

from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed


class IllegalTransition(Exception):
    """非法状态转移。API 层转成 409。"""


# ---------------------------------------------------------------------------
# test_round：待验收 -> 通过 | 打回（都是终态，不可逆）
# ---------------------------------------------------------------------------
class TestRoundMachine(StateMachine):
    """验收轮次状态机：待验收 → 通过 / 打回（终态）。"""

    待验收 = State(initial=True)
    通过 = State(final=True)
    打回 = State(final=True)

    判通过 = 待验收.to(通过)
    判打回 = 待验收.to(打回)


# 中文状态名 → 事件名（供 can_transition 查表）
ROUND_EVENT_BY_TARGET = {"通过": "判通过", "打回": "判打回"}


def round_can_transition(current: str, target: str) -> bool:
    """验收轮次：只能从「待验收」流转，且只能到两个终态之一。"""
    event = ROUND_EVENT_BY_TARGET.get(target)
    if event is None:
        return False
    try:
        machine = TestRoundMachine(start_value=current)
    except Exception:
        return False
    return event in {e.id for e in machine.allowed_events}


# ---------------------------------------------------------------------------
# follow_up：待处理 -> 处理中 -> 待确认 -> 已关闭；待确认 -> 处理中（复验不通过）
# ---------------------------------------------------------------------------
class FollowUpMachine(StateMachine):
    """工单状态机。

    待处理 → 处理中 → 待确认 → 已关闭
                        ↑         ↓
                        └── 复验不通过
    """

    待处理 = State(initial=True)
    处理中 = State()
    待确认 = State()
    已关闭 = State(final=True)

    开始处理 = 待处理.to(处理中)
    提交复验 = 处理中.to(待确认)
    复验通过 = 待确认.to(已关闭)
    复验不通过 = 待确认.to(处理中)


# 目标状态 → 需要触发的事件（同一目标可能有多条来源，按当前状态取可用的）
FOLLOW_UP_EVENTS_BY_TARGET: dict[str, tuple[str, ...]] = {
    "处理中": ("开始处理", "复验不通过"),
    "待确认": ("提交复验",),
    "已关闭": ("复验通过",),
}


def follow_up_can_transition(current: str, target: str) -> bool:
    """工单能否从 current 转到 target。"""
    try:
        machine = FollowUpMachine(start_value=current)
    except Exception:
        return False
    allowed = {e.id for e in machine.allowed_events}
    return any(ev in allowed for ev in FOLLOW_UP_EVENTS_BY_TARGET.get(target, ()))


def follow_up_next_event(current: str, target: str) -> str | None:
    """返回从 current 到 target 需要触发的事件名（用于命令层记录事件）。"""
    try:
        machine = FollowUpMachine(start_value=current)
    except Exception:
        return None
    allowed = {e.id for e in machine.allowed_events}
    for ev in FOLLOW_UP_EVENTS_BY_TARGET.get(target, ()):
        if ev in allowed:
            return ev
    return None


# ---------------------------------------------------------------------------
# milestone：未开始 -> 进行中 -> 已完成 | 已延期
# ---------------------------------------------------------------------------
class MilestoneMachine(StateMachine):
    """里程碑状态机。"""

    未开始 = State(initial=True)
    进行中 = State()
    已完成 = State(final=True)
    已延期 = State()

    开始 = 未开始.to(进行中)
    完成 = 进行中.to(已完成)
    延期 = 进行中.to(已延期)
    恢复 = 已延期.to(进行中)
    延期后完成 = 已延期.to(已完成)


MILESTONE_EVENTS_BY_TARGET: dict[str, tuple[str, ...]] = {
    "进行中": ("开始", "恢复"),
    "已完成": ("完成", "延期后完成"),
    "已延期": ("延期",),
}


def milestone_can_transition(current: str, target: str) -> bool:
    """里程碑能否从 current 转到 target。"""
    try:
        machine = MilestoneMachine(start_value=current)
    except Exception:
        return False
    allowed = {e.id for e in machine.allowed_events}
    return any(ev in allowed for ev in MILESTONE_EVENTS_BY_TARGET.get(target, ()))


def milestone_next_event(current: str, target: str) -> str | None:
    try:
        machine = MilestoneMachine(start_value=current)
    except Exception:
        return None
    allowed = {e.id for e in machine.allowed_events}
    for ev in MILESTONE_EVENTS_BY_TARGET.get(target, ()):
        if ev in allowed:
            return ev
    return None


# ---------------------------------------------------------------------------
# 兼容：转移表常量（由上面的状态机定义镜像而来，供测试/文档引用）
# ---------------------------------------------------------------------------
FOLLOW_UP_TRANSITIONS: dict[str, set[str]] = {
    "待处理": {"处理中"},
    "处理中": {"待确认"},
    "待确认": {"已关闭", "处理中"},
    "已关闭": set(),
}

MILESTONE_TRANSITIONS: dict[str, set[str]] = {
    "未开始": {"进行中"},
    "进行中": {"已完成", "已延期"},
    "已延期": {"进行中", "已完成"},
    "已完成": set(),
}


__all__ = [
    "IllegalTransition",
    "TestRoundMachine",
    "FollowUpMachine",
    "MilestoneMachine",
    "round_can_transition",
    "follow_up_can_transition",
    "follow_up_next_event",
    "FOLLOW_UP_TRANSITIONS",
    "FOLLOW_UP_EVENTS_BY_TARGET",
    "milestone_can_transition",
    "milestone_next_event",
    "MILESTONE_TRANSITIONS",
    "MILESTONE_EVENTS_BY_TARGET",
    "TransitionNotAllowed",
]
