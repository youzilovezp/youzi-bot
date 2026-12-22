"""通知正文渲染：把 outbox payload 变成人能读懂的消息。

为什么单独一个模块：
原先 `dispatch_outbox` 直接把 `payload[:500]` 塞进消息，收件人收到的是
一段截断的 JSON（`{"round_id":"...","project_id":"..."}`），标题是事件 key
（`round.rejected`）。通知是给人看的，这个渲染层不能缺。

渲染分两层：
- 标题层：事件 key → 中文标签（与 notification_events.EVENT_TYPES 一致）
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
#
# 只有「指派」两类事件会发通知（见 notification_events），正文就两份。
# ---------------------------------------------------------------------------
def _dev_assigned(p: dict, ctx: dict) -> str:
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"你被指派为「{p.get('role', '主责')}」研发。",
        "后续的验收轮次就算在你头上了。",
    )


def _follow_up_assigned(p: dict, ctx: dict) -> str:
    title = ctx.get("follow_up_title") or "快速跟进工单"
    code = p.get("code")
    code_txt = f"（{code}）" if code else ""
    lines = [f"工单「{title}」{code_txt}指派给你处理。"]
    if p.get("project_id") or ctx.get("project_name"):
        lines.insert(0, f"项目：{_project(p.get('project_id'), ctx)}")
    if p.get("severity"):
        lines.append(f"严重度：{p.get('severity')}")
    lines.append("到看板或缺陷管理里就能开始处理。")
    return _lines(*lines)


def _event_label(event_type: Any) -> str:
    """事件 key → 中文标签；历史遗留的已下线事件 key 也给出人话，不把英文 key 漏给用户。"""
    from pmtool.services import notification_events as events_svc

    key = str(event_type or "")
    spec = events_svc.EVENT_TYPE_BY_KEY.get(key)
    if spec:
        return spec.label
    if key in events_svc.SYSTEM_EVENT_LABELS:
        return events_svc.SYSTEM_EVENT_LABELS[key]
    legacy = {
        "blocker.added": "新增阻塞项",
        "round.submitted": "提交了验收",
        "round.passed": "验收通过",
        "round.rejected": "验收被打回",
        "round.sla_overdue": "验收超时提醒",
        "follow_up.resolved": "工单提交复验",
        "follow_up.closed": "工单已关闭",
        "follow_up.verified": "工单已复验",
    }
    return legacy.get(key, key or "未知事件")


def _alert_failed(p: dict, ctx: dict) -> str:
    # 失败记录 ID 不进正文：收告警的人要在「通知 → 发送记录」里找到那条，
    # 正文里给一串 UUID 对他没有用，反而把真正要看的「原因」挤下去。
    # 标题已经是「通知没发出去」，正文里就不再重复这四个字。
    label = _event_label(p.get('failed_event_type'))
    lines = [
        f"哪件事：{label}",
        f"原因：{p.get('reason', '未知原因')}",
    ]
    if label != (p.get('failed_event_type') or '未知事件'):
        lines.append("到「通知」页可查看并重试。")
    return _lines(*lines)


# 事件 key → 正文渲染函数
_RENDERERS = {
    "dev.assigned": _dev_assigned,
    "follow_up.assigned": _follow_up_assigned,
    "system.notify_failed": _alert_failed,
}


def render_title(event_type: str) -> str:
    """事件 key → 中文标题。

    标题来自 notification_events（唯一来源，避免两处漂移）：
    业务事件取 EVENT_TYPES 的 label，系统事件取 SYSTEM_EVENT_LABELS；
    都找不到就退回 key 本身。
    """
    from pmtool.services import notification_events as events_svc

    spec = events_svc.EVENT_TYPE_BY_KEY.get(event_type)
    if spec:
        return spec.label
    return events_svc.SYSTEM_EVENT_LABELS.get(event_type, event_type)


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


# 「发出的」视角：同一条通知，发件人看到的是「我把它指派给了谁」
# ---------------------------------------------------------------------------
def _dev_assigned_for_actor(p: dict, ctx: dict) -> str:
    dev = _name(ctx.get("users", {}), p.get("dev_id"))
    return _lines(
        f"项目：{_project(p.get('project_id'), ctx)}",
        f"你把「{p.get('role', '主责')}」研发指派给了 {dev}。",
    )


def _follow_up_assigned_for_actor(p: dict, ctx: dict) -> str:
    title = ctx.get("follow_up_title") or "快速跟进工单"
    code = p.get("code")
    code_txt = f"（{code}）" if code else ""
    who = _name(ctx.get("users", {}), p.get("assignee_id"))
    lines = [f"你把工单「{title}」{code_txt}指派给了 {who}。"]
    if p.get("project_id") or ctx.get("project_name"):
        lines.insert(0, f"项目：{_project(p.get('project_id'), ctx)}")
    if p.get("severity"):
        lines.append(f"严重度：{p.get('severity')}")
    return _lines(*lines)


_ACTOR_RENDERERS = {
    "dev.assigned": _dev_assigned_for_actor,
    "follow_up.assigned": _follow_up_assigned_for_actor,
}


def render_body_for_actor(event_type: str, payload: Any, context: dict | None = None) -> str:
    """「发出的」视角的正文：收件人收到的是「指派给你」，发件人看到的是「指派给了谁」。

    没有专属发件视角的事件（比如系统告警）退回收件人同一份正文 —— 宁可一样，不编。
    """
    data = _load(payload)
    ctx = context or {}
    renderer = _ACTOR_RENDERERS.get(event_type)
    if renderer is None:
        return render_body(event_type, payload, context)
    try:
        return renderer(data, ctx)
    except Exception:
        return render_body(event_type, payload, context)


__all__ = ["render_title", "render_body", "render_body_for_actor"]
