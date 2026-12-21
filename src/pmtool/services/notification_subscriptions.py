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
    ALERT_EVENT_TYPE: "通知没发出去",
}


EVENT_TYPES: tuple[EventTypeSpec, ...] = (
    EventTypeSpec(
        "round.submitted",
        "有人提交了验收",
        "研发交了一版，等验收人判通过还是打回",
        ("qa", "lead"),
    ),
    EventTypeSpec(
        "round.rejected",
        "验收被打回",
        "这一版被打回了，登记的问题变成待处理的工单",
        ("lead",),
    ),
    EventTypeSpec(
        "round.passed",
        "验收通过",
        "这一版验收通过了",
        ("lead",),
    ),
    EventTypeSpec(
        "round.sla_overdue",
        "验收超时",
        "这一版交上来超过约定时间还没判，已经通知管理员",
        ("lead",),
    ),
    EventTypeSpec(
        "follow_up.resolved",
        "提交复验",
        "研发说改好了，等你确认",
        ("qa", "lead"),
    ),
    EventTypeSpec(
        "follow_up.verified",
        "复验没通过",
        "确认没改好，工单退回给负责人继续处理",
        ("lead",),
    ),
    EventTypeSpec(
        "follow_up.closed",
        "工单关闭",
        "确认通过，工单已经结束",
        ("lead",),
    ),
    EventTypeSpec(
        "dev.assigned",
        "指派了负责人",
        "有人让你接手某个项目",
        (),
        default_hint="被指派的研发本人",
    ),
    EventTypeSpec(
        "blocker.added",
        "新增阻塞",
        "项目卡住了，需要负责人处理",
        (),
        default_hint="阻塞负责人、项目 PM",
    ),
    EventTypeSpec(
        "blocker.cleared",
        "阻塞解除",
        "卡住的地方已经通了",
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


def reset_subscription(session: Session, actor: User, event_type: str) -> dict:
    """把一种事件恢复成「默认（按角色发）」。

    为什么需要这个：之前只能订阅 / 退订，**退订之后回不去默认** ——
    用户的意图是「按角色发就好」，但没这个出口，只能退订了事，
    结果该收的收不到。这是三态里唯一缺的一态。

    做法：把订阅行删掉（没行 = 走默认路由，跟从没设过一样）。
    删行而不是再写一行「默认」：默认路由是**读时判定**的，
    留一行会让「默认」变成另一种显式状态，判定逻辑要多一个分支。

    已经退订的行也删：它表达的是「我不要」，而用户现在说「按角色发」，
    两者直接矛盾，删掉就是回到默认值。
    """
    spec = _validate_event_type(event_type)

    sub = session.execute(
        select(NotificationSubscription).where(
            NotificationSubscription.user_id == actor.id,
            NotificationSubscription.event_type == event_type,
        )
    ).scalar_one_or_none()

    if sub is not None:
        session.delete(sub)
        session.flush()
        audit_svc.record_changes(
            session,
            "notification_subscription",
            sub.id,
            {
                "event_type": (None, event_type),
                "subscribed": (True, None),
            },
            actor.id,
        )

    return {
        "event_type": spec.key,
        "label": spec.label,
        "subscribed": None,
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
