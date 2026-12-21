"""通知正文渲染：把 outbox payload 变成人能读懂的消息。

为什么单独一个模块：
原先 `dispatch_outbox` 直接把 `payload[:500]` 塞进消息，收件人收到的是
一段截断的 JSON（`{"round_id":"...","project_id":"..."}`），标题是事件 key
（`round.rejected`）。通知是给人看的，这个渲染层不能缺。

渲染分两层：
- 标题层：事件 key → 中文标签（与 notification_subscriptions.EVENT_TYPES 一致）
- 正文层：按事件类型从 payload 拼出人话，缺字段时降级成通用文案

**降级原则**：渲染不出来不抛异常，退回「事件名 + 原始 payload 摘要」。
通知发不出去比发一句干巴巴的文案更糟，但发一句没信息量的文案至少还留了痕迹。
"""

from __future__ import annotations

import json
from typing import Any


def _load(payload: Any) -> dict:
    """payload 可能是 str（库里存的是 JSON 文本）或 dict（测试里直接传）。"""
    if isinstance(payload, dict):
        return payload
    if not payload:
        return {}
    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _name(users: dict[str, str], user_id: Any) -> str:
    """按 id 取人名；取不到就退回 id 本身（总比空强）。"""
    if not user_id:
        return "未指定"
    return users.get(str(user_id), str(user_id))


def _project(project_id: Any, ctx: dict) -> str:
    """项目名优先取 context 里的名字，取不到退回 id。"""
    name = ctx.get("project_name")
    if name:
        return str(name)
    return str(project_id) if project_id else "未知项目"


def _lines(*parts: str) -> str:
    """去掉空行，合成正文。"""
    return "\n".join(p for p in parts if p)


# ---------------------------------------------------------------------------
# 各事件类型的正文渲染
# ---------------------------------------------------------------------------
def _round_submitted(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"第 {p.get('round_no', '?')} 轮已经交上来了，等验收人判结论。",
    )


def _round_rejected(p: dict, ctx: dict) -> str:
    count = p.get("follow_up_count")
    count_txt = f"，共生成 {count} 条快速跟进工单" if count else ""
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"验收被打回{count_txt}。",
        "这一轮不算通过，改好之后再交一版就行。",
    )


def _round_passed(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"第 {p.get('round_no', '?')} 轮验收通过了。",
    )


def _round_sla_overdue(p: dict, ctx: dict) -> str:
    hours = p.get("sla_hours", "?")
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"第 {p.get('round_no', '?')} 轮交上来超过 {hours} 小时了，还没判结论。",
        "请验收人尽快判通过或打回。",
    )


def _follow_up_resolved(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"工单「{ctx.get('follow_up_title') or '快速跟进工单'}」已修复并提交复验，等待确认。",
    )


def _follow_up_verified(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"工单「{ctx.get('follow_up_title') or '快速跟进工单'}」复验不通过，已退回处理中。",
    )


def _follow_up_closed(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"工单「{ctx.get('follow_up_title') or '快速跟进工单'}」复验通过，已关闭。",
    )


def _dev_assigned(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"你被指派为「{p.get('role', '主责')}」研发。",
        "后续的验收轮次就算在你头上了。",
    )


def _blocker_added(p: dict, ctx: dict) -> str:
    owner = _name(ctx.get("users", {}), p.get("owner_id"))
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"新增阻塞（{p.get('level', '中')}）：{p.get('title', '')}",
        f"负责人：{owner}",
    )


def _blocker_cleared(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"阻塞项已解除：{p.get('title', '')}",
    )


def _event_label(event_type: Any) -> str:
    """事件 key → 中文标签；查不到就退回 key（不猜）。

    失败告警原来直接写「通知投递失败：follow_up.closed」，
    收告警的人看不懂 follow_up 是什么 —— 那是内部事件代码。
    """
    from pmtool.services import notification_subscriptions as subs_svc

    key = str(event_type or "")
    spec = subs_svc.EVENT_TYPE_BY_KEY.get(key)
    if spec:
        return spec.label
    return subs_svc.SYSTEM_EVENT_LABELS.get(key, key or "未知事件")


def _alert_failed(p: dict, ctx: dict) -> str:
    # 失败记录 ID 不进正文：收告警的人要在「通知 → 发送记录」里找到那条，
    # 正文里给一串 UUID 对他没有用，反而把真正要看的「原因」挤下去。
    # 标题已经是「通知没发出去」，正文里就不再重复这四个字。
    label = _event_label(p.get('failed_event_type'))
    return _lines(
        f"哪件事：{label}",
        f"原因：{p.get('reason', '未知原因')}",
        "到「通知」页的发送记录里可以重发。",
    )


# 事件 key → 正文渲染函数
_RENDERERS = {
    "round.submitted": _round_submitted,
    "round.rejected": _round_rejected,
    "round.passed": _round_passed,
    "round.sla_overdue": _round_sla_overdue,
    "follow_up.resolved": _follow_up_resolved,
    "follow_up.verified": _follow_up_verified,
    "follow_up.closed": _follow_up_closed,
    "dev.assigned": _dev_assigned,
    "blocker.added": _blocker_added,
    "blocker.cleared": _blocker_cleared,
    "system.notify_failed": _alert_failed,
}


def render_title(event_type: str) -> str:
    """事件 key → 中文标题。

    标题来自 notification_subscriptions（唯一来源，避免两处漂移）：
    业务事件取 EVENT_TYPES 的 label，系统事件取 SYSTEM_EVENT_LABELS；
    都找不到就退回 key 本身。
    """
    from pmtool.services import notification_subscriptions as subs_svc

    spec = subs_svc.EVENT_TYPE_BY_KEY.get(event_type)
    if spec:
        return spec.label
    return subs_svc.SYSTEM_EVENT_LABELS.get(event_type, event_type)


def render_body(event_type: str, payload: Any, context: dict | None = None) -> str:
    """把 payload 渲染成通知正文。

    context 里可以带补充信息（users: {id: name}、project_name、follow_up_title），
    这些是 payload 里没有、但渲染时需要的东西。
    """
    data = _load(payload)
    ctx = context or {}
    renderer = _RENDERERS.get(event_type)
    if renderer is None:
        # 未知事件：不猜内容，保留原始 payload 摘要（总比空白强）
        raw = payload if isinstance(payload, str) else json.dumps(data, ensure_ascii=False)
        return f"事件：{event_type}\n原始数据：{(raw or '')[:300]}"
    try:
        return renderer(data, ctx)
    except Exception:
        # 渲染失败不能拖垮通知发送
        return f"事件：{event_type}\n原始数据：{json.dumps(data, ensure_ascii=False)[:300]}"


__all__ = ["render_title", "render_body"]
