"""通知事件清单（唯一来源）。

产品口径：**只在「指派」时发通知** —— 有人被指派接手一个项目、或者被指派
处理一张缺陷工单，就私聊告诉他本人。别的状态变化（提交验收 / 打回 / 通过 /
关闭 / 阻塞 / 超时）都不再发通知：那些已经写在看板和处理记录里，谁要知道
自己去看，不需要一条一条推。

之前这里有一整张「人 × 事件类型 × 三态」的订阅矩阵（12 个事件），实测没
人维护，界面又重。订阅表已随之下掉（alembic 删表），通知对象完全由事件
本身的定义决定。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EventTypeSpec:
    """一种会发通知的事件。"""

    key: str
    label: str
    description: str
    # 通知谁（一句话，发送记录与文档都引用它）
    recipient_hint: str


# 系统事件：通知投递失败告警（不是业务事件，只给 lead）。
ALERT_EVENT_TYPE = "system.notify_failed"

SYSTEM_EVENT_LABELS: dict[str, str] = {
    ALERT_EVENT_TYPE: "通知没发出去",
}


EVENT_TYPES: tuple[EventTypeSpec, ...] = (
    EventTypeSpec(
        "dev.assigned",
        "指派了项目负责人",
        "有人让你接手某个项目",
        "被指派的研发本人",
    ),
    EventTypeSpec(
        "follow_up.assigned",
        "指派了工单负责人",
        "有人把一张缺陷工单指派给你处理",
        "被指派的工单负责人本人",
    ),
)

EVENT_TYPE_KEYS: tuple[str, ...] = tuple(e.key for e in EVENT_TYPES)

EVENT_TYPE_BY_KEY: dict[str, EventTypeSpec] = {e.key: e for e in EVENT_TYPES}


__all__ = [
    "ALERT_EVENT_TYPE",
    "SYSTEM_EVENT_LABELS",
    "EventTypeSpec",
    "EVENT_TYPES",
    "EVENT_TYPE_KEYS",
    "EVENT_TYPE_BY_KEY",
]
