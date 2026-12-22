"""通知发送记录的 HTTP 端点。

产品口径（2026-12 修订）：**只在指派时私聊通知被指派的人**（项目负责人 /
工单负责人）。之前那张「人 × 事件类型 × 三态」的订阅矩阵（12 个事件）连同
订阅表一起砍掉 —— 没人维护，界面又重。

界面上这张表是「个人账号的通知记录」（2026-12-24）：默认只列**收件人是我**
的那些（`mine=1` 为显式形，前端总是带它），而不是给全员看一份别人的发送流水。

    GET  /api/notification/outbox?mine=1   我的通知记录（含失败原因）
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
    limit: int = Query(default=50, ge=1, le=200),
):
    """通知记录：每条通知的状态、尝试次数、失败原因。

    `mine=True` 只要收件人是我自己的那些 —— 通知列表页就是按这个口径用的，
    别人收到的指派通知不该出现在我的「通知记录」里。
    """
    q = session.query(NotificationOutbox)
    if status:
        q = q.filter(NotificationOutbox.status == status)
    if event_type:
        q = q.filter(NotificationOutbox.event_type == event_type)
    # mine 过滤发生在内存里（收件人由 payload 推出来，SQL 里没有这一列），
    # 所以先多取一些再截断，否则 limit 之后可能一条都不剩。
    fetch = limit if not mine else min(limit * 4, 800)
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
        # 收件人姓名：谁该收到这条私聊（发送记录对全员可见，看的人要能对上人）
        try:
            people = notify.resolve_recipients(session, o.event_type, payload)
            recipient_names = [u.name for u in people]
            recipient_ids = [u.id for u in people]
        except Exception:  # 渲染失败不能把整个列表拖垮
            recipient_names = []
            recipient_ids = []
        if mine and user.id not in recipient_ids:
            continue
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
                "recipient_names": recipient_names,
                # 渲染后的正文（人能读懂的那份），原始 payload 仍保留在 payload 字段
                "body": notification_text.render_body(o.event_type, o.payload, ctx),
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
