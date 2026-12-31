"""通知发送记录的 HTTP 端点。

产品口径（2026-12 修订）：**只在指派时私聊通知被指派的人**（项目负责人 /
工单负责人）。之前那张「人 × 事件类型 × 三态」的订阅矩阵（12 个事件）连同
订阅表一起砍掉 —— 没人维护，界面又重。

界面上这张表是「每个人自己的通知记录」（2026-12-24 修订）：既包括**收到的**
（别人指派给我），也包括**发出的**（我指派给了别人）。不是管理员专属，也不把
不相干的别人的流水混进来。

    GET  /api/notification/outbox?mine=1   我的通知记录（收到的 + 发出的）
    POST /api/notification/outbox/{id}/retry   重试一条失败的通知
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import NotificationOutbox, User
from pmtool.services import notification_text, notify
from pmtool.services.notify import _render_context

router = APIRouter(prefix="/api/notification", tags=["notification"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


# ---------------------------------------------------------------------------
# 发送记录（outbox）
# ---------------------------------------------------------------------------
@router.get("/outbox")
def api_outbox(
    session: SessionDep,
    user: UserDep,
    status: str | None = None,
    event_type: str | None = None,
    mine: bool = False,
    direction: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    """通知记录：每条通知的状态、尝试次数、失败原因。

    `mine=True` 是「每个人自己的记录」：**我收到的（收件人是我）∪ 我发出的（actor 是我）**。
    不是管理员专属，也不是全员看别人的流水。
    `direction`（收到的 / 发出的）再按方向细分；它只在与自己相关的行上有值。
    """
    if direction and direction not in ("收到的", "发出的"):
        raise HTTPException(status_code=400, detail="direction 只能是 收到的 / 发出的")
    q = session.query(NotificationOutbox)
    if status:
        q = q.filter(NotificationOutbox.status == status)
    if event_type:
        q = q.filter(NotificationOutbox.event_type == event_type)
    # mine / direction 过滤发生在内存里（收件人与发件人都由 payload 推出来，
    # SQL 里没有这两列），所以先多取一些再截断，否则 limit 之后可能一条都不剩。
    fetch = limit if not (mine or direction) else min(limit * 4, 800)
    rows = q.order_by(NotificationOutbox.created_at.desc()).limit(fetch).all()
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
        # 收件人姓名：谁该收到这条私聊（列表里要能对上人）
        try:
            people = notify.resolve_recipients(session, o.event_type, payload)
            recipient_names = [u.name for u in people]
            recipient_ids = [u.id for u in people]
        except Exception:  # 渲染失败不能把整个列表拖垮
            recipient_names = []
            recipient_ids = []
        # 发件人：payload.actor_id（新数据才有；旧数据没有就分不出谁发的）
        actor_id = payload.get("actor_id")
        is_recipient = user.id in recipient_ids
        is_actor = bool(actor_id) and actor_id == user.id
        if mine and not (is_recipient or is_actor):
            continue
        # 方向：同一条既是收件人又是发件人时归「收到的」（自己给自己指派本来就不发通知）
        if is_recipient:
            dir_label = "收到的"
        elif is_actor:
            dir_label = "发出的"
        else:
            dir_label = None
        if direction and dir_label != direction:
            continue
        actor_name = None
        if actor_id:
            actor_u = session.get(User, actor_id)
            actor_name = actor_u.name if actor_u else None
        # 正文按视角渲染：收到的是「指派给你」，发出的是「你指派给了谁」
        if dir_label == "发出的":
            body = notification_text.render_body_for_actor(o.event_type, o.payload, ctx)
        else:
            body = notification_text.render_body(o.event_type, o.payload, ctx)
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
                # 表格里显示的短版（「99992351 · 飞书账号填错了」）。
                # last_error 是长版，留给 title 与排查；列宽装不下长版。
                "last_error_short": notify.short_error_hint(o.last_error),
                "recipient_names": recipient_names,
                "actor_id": actor_id,
                "actor_name": actor_name,
                # 收到的 / 发出的 / null（与自己无关，只有不带 mine 的排查视角会看到）
                "direction": dir_label,
                # 渲染后的正文（人能读懂的那份），原始 payload 仍保留在 payload 字段
                "body": body,
                "payload": o.payload,
            }
        )
    return out[:limit]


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
