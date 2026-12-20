"""通知订阅：人 × 事件类型。

对应需求「通知订阅与发送记录」与 docs/01 §2.7「事件 → 接收人映射可配置」。

之前那套是 services/notify.py 里的 DEFAULT_ROUTES 常量，硬编码在代码里，
用户改不了、也看不见自己会被通知什么。这个模块把订阅落到库表里。

语义：**显式订阅优先**（见 models_ext.NotificationSubscription 的注释）
    显式订阅 → 收到
    显式退订 → 不收
    无记录   → 走默认角色路由

事件类型全集见 EVENT_TYPES。这里定义的每个类型都必须有：
    - 中文名与说明（界面要显示）
    - 默认接收角色（没订阅时按角色广播）
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import User
from pmtool.models_ext import NotificationSubscription
from pmtool.services import audit as audit_svc


@dataclass(frozen=True)
class EventTypeSpec:
    """一种可订阅的事件。"""

    key: str
    label: str
    description: str
    # 默认接收角色（没订阅时按角色广播）
    default_roles: tuple[str, ...] = ()
    # 默认接收人的口语化说明；默认路由不是「按角色广播」时用它（否则界面会显示「不通知」）
    default_hint: str | None = None


# 系统事件：通知投递失败告警。
# 不给用户订阅（这不是「业务事件」，是系统对 lead 的告警），但要有中文名与路由。
# 放在这里而不是 notify.py：事件元数据的唯一来源，避免两处漂移。
ALERT_EVENT_TYPE = "system.notify_failed"

SYSTEM_EVENT_LABELS: dict[str, str] = {
    ALERT_EVENT_TYPE: "通知投递失败",
}


EVENT_TYPES: tuple[EventTypeSpec, ...] = (
    EventTypeSpec(
        "round.submitted",
        "提交验收",
        "研发提交了新一轮验收，待验收人来判结论",
        ("qa", "lead"),
    ),
    EventTypeSpec(
        "round.rejected",
        "验收打回",
        "一轮验收被判打回，问题已生成快速跟进工单",
        ("lead",),
    ),
    EventTypeSpec(
        "round.passed",
        "验收通过",
        "一轮验收通过",
        ("lead",),
    ),
    EventTypeSpec(
        "round.sla_overdue",
        "验收超时",
        "一轮验收超过 SLA 仍待判结论，已自动升级",
        ("lead",),
    ),
    EventTypeSpec(
        "follow_up.resolved",
        "提交复验",
        "研发修复完成，工单进入待确认",
        ("qa", "lead"),
    ),
    EventTypeSpec(
        "follow_up.verified",
        "复验不通过",
        "复验没通过，工单退回处理中",
        ("lead",),
    ),
    EventTypeSpec(
        "follow_up.closed",
        "工单关闭",
        "复验通过，工单已关闭",
        ("lead",),
    ),
    EventTypeSpec(
        "dev.assigned",
        "指派研发",
        "有人把你指派为某个项目的研发，接手记录已建立",
        (),
        default_hint="被指派的研发本人",
    ),
    EventTypeSpec(
        "blocker.added",
        "新增阻塞",
        "项目出现阻塞项，需要阻塞负责人处理",
        (),
        default_hint="阻塞负责人、项目 PM",
    ),
    EventTypeSpec(
        "blocker.cleared",
        "阻塞解除",
        "阻塞项已解除",
        (),
        default_hint="阻塞负责人、项目 PM",
    ),
)

EVENT_TYPE_KEYS: tuple[str, ...] = tuple(e.key for e in EVENT_TYPES)

EVENT_TYPE_BY_KEY: dict[str, EventTypeSpec] = {e.key: e for e in EVENT_TYPES}


class SubscriptionError(Exception):
    """订阅操作错误（API 层转 400）。"""


def _validate_event_type(event_type: str) -> EventTypeSpec:
    spec = EVENT_TYPE_BY_KEY.get(event_type)
    if spec is None:
        raise SubscriptionError(
            f"未知的事件类型: {event_type}"
            f"（可选：{', '.join(EVENT_TYPE_KEYS)}）"
        )
    return spec


# ---------------------------------------------------------------------------
# 订阅状态查询
# ---------------------------------------------------------------------------
def get_subscriptions(session: Session, user_id: str) -> dict[str, str | None]:
    """一个人对所有事件类型的订阅状态。

    返回 {event_type: "subscribed" | "unsubscribed" | None}
    None = 没有记录（走默认角色路由）
    """
    rows = session.execute(
        select(NotificationSubscription).where(
            NotificationSubscription.user_id == user_id
        )
    ).scalars().all()
    out: dict[str, str | None] = {k: None for k in EVENT_TYPE_KEYS}
    for r in rows:
        out[r.event_type] = "unsubscribed" if r.deleted_at is not None else "subscribed"
    return out


def set_subscription(
    session: Session, actor: User, event_type: str, subscribed: bool
) -> dict:
    """订阅 / 退订一种事件。

    - 订阅：没有行就建；有行但已退订就复活（deleted_at 置空）
    - 退订：有行就标 deleted_at；没有行就建一条「已退订」的行
      （否则「退订」这个意图无处存放，下次默认路由改了还是会收到）
    """
    spec = _validate_event_type(event_type)
    now = datetime.now(timezone.utc)

    sub = session.execute(
        select(NotificationSubscription).where(
            NotificationSubscription.user_id == actor.id,
            NotificationSubscription.event_type == event_type,
        )
    ).scalar_one_or_none()

    if sub is None:
        sub = NotificationSubscription(
            user_id=actor.id,
            event_type=event_type,
            deleted_at=None if subscribed else now,
        )
        session.add(sub)
        session.flush()
    else:
        was = "subscribed" if sub.deleted_at is None else "unsubscribed"
        now_state = "subscribed" if subscribed else "unsubscribed"
        if was != now_state:
            sub.deleted_at = None if subscribed else now
            session.flush()

    audit_svc.record_changes(
        session,
        "notification_subscription",
        sub.id,
        {
            "event_type": (None, event_type),
            "subscribed": (None, subscribed),
        },
        actor.id,
    )
    return {
        "event_type": spec.key,
        "label": spec.label,
        "subscribed": subscribed,
    }


def set_subscriptions_bulk(
    session: Session, actor: User, items: list[tuple[str, bool]]
) -> list[dict]:
    """批量设置（一批勾选框一次提交）。"""
    return [set_subscription(session, actor, ev, sub) for ev, sub in items]


# ---------------------------------------------------------------------------
# 订阅生效判定（供 notify.resolve_recipients 用）
# ---------------------------------------------------------------------------
def subscription_decisions(session: Session, event_type: str) -> dict[str, bool]:
    """某事件类型上，所有人的「显式订阅 / 显式退订」决定。

    返回 {user_id: True(收) / False(不收)}，只包含**有显式记录**的人。
    没记录的人不在这个 dict 里，由默认路由决定。
    """
    rows = session.execute(
        select(NotificationSubscription).where(
            NotificationSubscription.event_type == event_type
        )
    ).scalars().all()
    return {r.user_id: (r.deleted_at is None) for r in rows}


__all__ = [
    "EventTypeSpec",
    "EVENT_TYPES",
    "EVENT_TYPE_KEYS",
    "EVENT_TYPE_BY_KEY",
    "SubscriptionError",
    "get_subscriptions",
    "set_subscription",
    "set_subscriptions_bulk",
    "subscription_decisions",
]
