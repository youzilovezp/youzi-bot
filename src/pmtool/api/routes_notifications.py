"""通知订阅与发送记录的 HTTP 端点。

对应需求「通知订阅与发送记录」：
    GET  /api/notification/event-types      可订阅的事件类型清单
    GET  /api/notification/subscriptions    我的订阅状态
    POST /api/notification/subscriptions    订阅 / 退订（批量）
    GET  /api/notification/outbox           发送记录（含失败原因）
    POST /api/notification/outbox/{id}/retry  重试一条失败的通知

订阅粒度：人 × 事件类型。
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import NotificationOutbox, User
from pmtool.services import notification_subscriptions as subs_svc
from pmtool.services import notification_text
from pmtool.services.notify import _render_context

router = APIRouter(prefix="/api/notification", tags=["notification"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class SubscriptionItem(BaseModel):
    event_type: str
    subscribed: bool


class SetSubscriptionsIn(BaseModel):
    items: list[SubscriptionItem] = Field(min_length=1, max_length=50)


class ResetSubscriptionIn(BaseModel):
    event_type: str


# ---------------------------------------------------------------------------
# 事件类型清单
# ---------------------------------------------------------------------------
@router.get("/event-types")
def api_event_types(session: SessionDep, user: UserDep):
    """可订阅的事件类型（含中文名、说明、默认接收角色）。

    带 my_state：当前登录的人对这个事件的订阅状态。
    """
    states = subs_svc.get_subscriptions(session, user.id)
    return [
        {
            "key": e.key,
            "label": e.label,
            "description": e.description,
            "default_roles": list(e.default_roles),
            # 默认路由不是「按角色广播」时（指派研发只通知本人、阻塞通知负责人），
            # 用这句说明默认通知谁，否则界面会显示「不通知」，让人以为收不到
            "default_hint": e.default_hint,
            "my_state": states.get(e.key),
        }
        for e in subs_svc.EVENT_TYPES
    ]


# ---------------------------------------------------------------------------
# 我的订阅
# ---------------------------------------------------------------------------
@router.get("/subscriptions")
def api_my_subscriptions(session: SessionDep, user: UserDep):
    states = subs_svc.get_subscriptions(session, user.id)
    return [
        {
            "event_type": e.key,
            "label": e.label,
            "subscribed": states.get(e.key) == "subscribed",
            "state": states.get(e.key),
        }
        for e in subs_svc.EVENT_TYPES
    ]


@router.post("/subscriptions")
def api_set_subscriptions(body: SetSubscriptionsIn, session: SessionDep, user: UserDep):
    """批量订阅 / 退订。"""
    try:
        results = subs_svc.set_subscriptions_bulk(
            session, user, [(i.event_type, i.subscribed) for i in body.items]
        )
    except subs_svc.SubscriptionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return results


@router.post("/subscriptions/reset")
def api_reset_subscription(
    body: ResetSubscriptionIn, session: SessionDep, user: UserDep
):
    """把一种事件恢复成「默认（按角色发）」。

    之前只能订阅 / 退订，退订之后**回不去默认** —— 用户的意图是
    「按角色发就好」，但没这个出口。现在补上这一态。
    """
    try:
        return subs_svc.reset_subscription(session, user, body.event_type)
    except subs_svc.SubscriptionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ---------------------------------------------------------------------------
# 发送记录（outbox）
# ---------------------------------------------------------------------------
@router.get("/outbox")
def api_outbox(
    session: SessionDep,
    user: UserDep,
    status: str | None = None,
    event_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    """通知发送记录：每条通知的状态、尝试次数、失败原因。"""
    q = session.query(NotificationOutbox)
    if status:
        q = q.filter(NotificationOutbox.status == status)
    if event_type:
        q = q.filter(NotificationOutbox.event_type == event_type)
    rows = q.order_by(NotificationOutbox.created_at.desc()).limit(limit).all()
    out = []
    for o in rows:
        # 列表里的正文要带项目名 / 工单标题：发送时 notify.dispatch_outbox 传了
        # _render_context，这里若不传就会退回「未知项目」或裸 UUID（实测发送记录
        # 全是 `项目：未知项目` / `项目：45dfe14e-…` / `工单「快速跟进工单」`）。
        try:
            payload = json.loads(o.payload) if o.payload else {}
        except (TypeError, ValueError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        ctx = _render_context(session, payload, o.event_type)
        out.append(
            {
                "id": o.id,
                "event_type": o.event_type,
                "event_label": notification_text.render_title(o.event_type),
                "idempotency_key": o.idempotency_key,
                "status": o.status,
                "attempts": o.attempts,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "sent_at": o.sent_at.isoformat() if o.sent_at else None,
                "feishu_message_id": o.feishu_message_id,
                "last_error": o.last_error,
                # 渲染后的正文（人能读懂的那份），原始 payload 仍保留在 payload 字段
                "body": notification_text.render_body(o.event_type, o.payload, ctx),
                "payload": o.payload,
            }
        )
    return out


@router.post("/outbox/{outbox_id}/retry")
def api_retry_outbox(outbox_id: str, session: SessionDep, user: UserDep):
    """把一条失败/跳过的通知重新置为「待发」，等待 worker 再发。

    注意：这是**重试**，不是补发，幂等键不变，避免重复发送。
    """
    out = session.get(NotificationOutbox, outbox_id)
    if out is None:
        raise HTTPException(status_code=404, detail=f"通知记录不存在: {outbox_id}")
    if out.status == "已发":
        raise HTTPException(status_code=400, detail="这条已经发过了，重试没有意义")
    out.status = "待发"
    out.attempts = 0
    out.last_error = None
    session.flush()
    return {"id": out.id, "status": out.status}
