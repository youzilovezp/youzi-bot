"""飞书通知：事件 → 接收人映射 + outbox 消费 + 限频/重试/降级。

对应 docs/01-solution-v2.md 4.3 / 6.1 / 6.4：
- outbox 是真需要的：幂等键、重试、限频、事件→接收人映射
- 限频：同一用户 5 QPS、群内机器人共享 5 QPS（实测官方文档）
- 降级：open_id 映射失败 / 机器人被移出群 → outbox 标记失败 + 系统内待办兜底
- 凭据读环境变量；本地用 mock（不真发）

不做的事（明确边界）：
- 群 Webhook 不 @ 人（自定义机器人拿不到 open_id，@ 人也需要自建应用）
- 不做离线通知之外的自动化编排
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.orm import Session

from pmtool.models import FollowUp, NotificationOutbox, Project, Rejection, TestRound, User
from pmtool.services import notification_text

# 官方文档实测限频（doc-fetch/im-v1_message_create.md:13）
SAME_USER_QPS = 5
SAME_CHAT_QPS = 5

# 重试策略：指数退避
MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 2


# ---------------------------------------------------------------------------
# 事件 → 接收人映射（可配）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EventRoute:
    """一条路由：事件类型 → 接收人角色（+ 是否通知项目 PM）。"""

    roles: tuple[str, ...] = ()
    include_pm: bool = False
    include_actor: bool = False


DEFAULT_ROUTES: dict[str, EventRoute] = {
    # 提交验收 → 通知验收人（qa）与 lead，让验收人知道待验收
    "round.submitted": EventRoute(roles=("qa", "lead")),
    # 判打回 → 通知责任研发（由 follow_up.assignee_id 决定）+ 项目 PM
    "round.rejected": EventRoute(roles=("lead",), include_pm=True),
    # 判通过 → 通知研发与 PM
    "round.passed": EventRoute(roles=("lead",), include_pm=True),
    # 验收超时（SLA 到期）→ 自动升级：通知 lead 与项目 PM
    "round.sla_overdue": EventRoute(roles=("lead",), include_pm=True),
    # 提交复验（待确认）→ 通知验收人
    "follow_up.resolved": EventRoute(roles=("qa", "lead")),
    # 复验不通过 → 通知负责人
    "follow_up.verified": EventRoute(roles=("lead",)),
    # 复验通过关闭 → 通知研发与 PM
    "follow_up.closed": EventRoute(roles=("lead",), include_pm=True),
    # 指派研发 → 只通知被指派的研发本人（指派人自己知道）
    "dev.assigned": EventRoute(),
    # 阻塞项 → 通知阻塞负责人 + 项目 PM
    "blocker.added": EventRoute(include_pm=True),
    "blocker.cleared": EventRoute(include_pm=True),
    # 投递失败告警 → 只给 lead（系统告警，不给用户订阅）
    "system.notify_failed": EventRoute(roles=("lead",)),
}


def resolve_recipients(
    session: Session,
    event_type: str,
    payload: dict,
    routes: dict[str, EventRoute] | None = None,
) -> list[User]:
    """按映射表找出接收人。返回去重后的 User 列表。

    规则：
    - 默认路由见 DEFAULT_ROUTES；调用方可传入自定义 routes 覆盖。
    - 「判打回」还要通知每条问题的 assignee（责任研发）。
    - 被指派者优先于角色广播；同一个用户只发一次。
    - **显式订阅优先**（notification_subscriptions 表）：
      用户显式订阅了某事件 → 一定收，即使默认路由不含他；
      用户显式退订了某事件 → 不收，即使默认路由含他。
      没有显式记录的人按默认路由走。
    """
    table = routes or DEFAULT_ROUTES
    route = table.get(event_type)
    # 没有默认路由的事件也可能有人显式订阅，所以不能提前返回
    recipients: dict[str, User] = {}

    def add(u: User | None) -> None:
        if u is not None and u.active:
            recipients[u.id] = u

    if route is not None:
        for role in route.roles:
            for u in session.query(User).filter(
                User.role == role, User.active.is_(True)
            ):
                add(u)

        if route.include_pm:
            project_id = payload.get("project_id")
            if project_id:
                proj = session.get(Project, project_id)
                if proj and proj.pm_id:
                    add(session.get(User, proj.pm_id))

        # 打回：每条问题的负责人也要收到
        if event_type == "round.rejected":
            for fid in payload.get("follow_up_ids", []) or []:
                fu = session.get(FollowUp, fid)
                if fu and fu.assignee_id:
                    add(session.get(User, fu.assignee_id))

        # 指派研发：只通知被指派的那个人（payload 里带 dev_id）
        if event_type == "dev.assigned":
            add(session.get(User, payload.get("dev_id")))

        # 阻塞项：阻塞负责人 + 项目 PM
        if event_type in ("blocker.added", "blocker.cleared"):
            add(session.get(User, payload.get("owner_id")))

    # 显式订阅 / 退订覆盖默认路由
    from pmtool.services import notification_subscriptions as subs_svc

    decisions = subs_svc.subscription_decisions(session, event_type)
    for uid, subscribed in decisions.items():
        if subscribed:
            add(session.get(User, uid))
        else:
            recipients.pop(uid, None)

    return list(recipients.values())


# ---------------------------------------------------------------------------
# 渲染上下文：payload 里没有、但文案需要的东西（人名、项目名、工单标题）
# ---------------------------------------------------------------------------
def _render_context(
    session: Session, payload: dict, event_type: str
) -> dict:
    """收集渲染正文要用的上下文。

    只查这次通知真正需要的字段：多一次查询就是多一次 IO，
    而通知是高频路径。
    """
    ctx: dict = {"users": {}}

    project_id = payload.get("project_id")
    if project_id:
        proj = session.get(Project, project_id)
        if proj:
            ctx["project_name"] = proj.name
            if proj.pm_id:
                pm = session.get(User, proj.pm_id)
                if pm:
                    ctx["users"][pm.id] = pm.name

    # 阻塞负责人（文案里要写「负责人：xxx」）
    owner_id = payload.get("owner_id")
    if owner_id:
        owner = session.get(User, owner_id)
        if owner:
            ctx["users"][owner.id] = owner.name

    # 工单标题（follow_up.* 的文案要写「工单「xxx」」）
    fu_id = payload.get("follow_up_id")
    if fu_id:
        fu = session.get(FollowUp, fu_id)
        if fu:
            ctx["follow_up_title"] = fu.title
            # follow_up.* 的 payload 只有 follow_up_id、没有 project_id：
            # 不从这里补项目名，通知正文会写「项目：未知项目」。
            if not ctx.get("project_name") and fu.project_id:
                proj = session.get(Project, fu.project_id)
                if proj:
                    ctx["project_name"] = proj.name
            if fu.assignee_id:
                assignee = session.get(User, fu.assignee_id)
                if assignee:
                    ctx["users"][assignee.id] = assignee.name

    return ctx


# ---------------------------------------------------------------------------
# 告警 lead：通知投递失败时告诉 lead（T4 验收标准）
# ---------------------------------------------------------------------------
def enqueue_alert(
    session: Session, failed_outbox_id: str, reason: str, failed_event_type: str = ""
) -> bool:
    """投递失败 → 给 lead 留一条告警通知。

    为什么用「再落一条 outbox」而不是直接发：
    - 失败的原因往往就是飞书通道本身有问题（机器人被移出群、限频、网络），
      直接发大概率也发不出去；落进 outbox 至少在系统内留了痕迹，
      发送记录页能看到失败原因（这正是「系统内待办」那层兜底）。
    - 告警走同一条幂等/重试/限频管线，不另开一条旁路。

    幂等键固定为 `system.notify_failed:{失败的 outbox id}`：
    同一条通知失败多少次都只告警一次，避免刷屏。

    **不告警告警**：告警事件自身失败时不再产生新告警，
    否则一次通道故障会自己放大成告警风暴。
    """
    from pmtool.services import notification_subscriptions as subs_svc

    if failed_event_type == subs_svc.ALERT_EVENT_TYPE:
        return False

    key = f"{subs_svc.ALERT_EVENT_TYPE}:{failed_outbox_id}"
    exists = (
        session.query(NotificationOutbox)
        .filter(NotificationOutbox.idempotency_key == key)
        .first()
    )
    if exists is not None:
        return False

    out = NotificationOutbox(
        event_type=subs_svc.ALERT_EVENT_TYPE,
        idempotency_key=key,
        payload=json.dumps(
            {
                "failed_outbox_id": failed_outbox_id,
                "failed_event_type": failed_event_type,
                "reason": reason[:300],
            },
            ensure_ascii=False,
        ),
        status="待发",
    )
    session.add(out)
    return True


# ---------------------------------------------------------------------------
# 发送器：接口 + mock + 真实实现（用官方 SDK / open-apis）
# ---------------------------------------------------------------------------
# 官方文档里的常见错误码 → 人话（发送记录页直接给人看，别只丢个数字）
# 来源：doc-fetch/im-v1_message_create.md 的错误码表
_ERROR_HINTS: dict[int, str] = {
    230006: "应用未启用机器人能力（控制台「添加应用能力」勾选机器人）且未发布版本",
    11205: "应用没有机器人能力（控制台「添加应用能力」里加机器人并发布版本）",
    230013: "目标用户不在机器人可用范围内：发布新版本时把该成员加进「可用范围」，"
            "再发布一次（也可能该成员已被管理员禁用；给机器人自己发也报这个，"
            "那是假阴性 —— 机器人不是成员）",
    230020: "机器人不在该群内，或群内没有发言权限",
    99992351: "open_id 无效或不存在（检查 users.feishu_open_id 是否填对）",
    99991672: "应用缺少所需权限（检查权限清单与已发布版本）",
}


def _explain_code(code: int | None) -> str:
    """错误码 → 能直接照着做的说明。

    界面上的「失败原因」是给人看的：只显示 230006 没人知道该干嘛。
    """
    hint = _ERROR_HINTS.get(code)
    if hint:
        return f"{code} — {hint}"
    return f"{code} — 见飞书开放平台文档"


# ---------------------------------------------------------------------------
# 接入自检：一次看清「凭据 / 权限 / 机器人能力」三件事
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FeishuHealth:
    """飞书接入状态。用来回答「现在能不能发真消息」。"""

    token_ok: bool
    scopes: tuple[str, ...]
    bot_ready: bool
    bot_name: str | None
    bot_open_id: str | None
    message_ready: bool
    problems: tuple[str, ...]


@dataclass(frozen=True)
class SendProbe:
    """一次真实发送的结果。"""

    ok: bool
    message_id: str | None
    code: int | None
    reason: str


@dataclass(frozen=True)
class OAuthProbe:
    """飞书 OAuth 登录是否就绪。"""

    ready: bool
    redirect_uri: str
    code: int | None
    reason: str


def check_oauth(redirect_uri: str) -> OAuthProbe:
    """探测飞书 OAuth 登录的回调地址是否已登记（只读，不登录）。

    为什么要这个：飞书 OAuth 的报错发生在**浏览器里** ——
    授权页显示「redirect_uri 请求不合法」，HTTP 200、页面是 JS，
    从后端日志里完全看不出问题。只能自己请求一次授权页，
    从内嵌的 JSON 里读 `code` 字段才知道结果。

    20029 = redirect_uri 请求不合法（回调地址没在后台登记，或不匹配）
    2000  = redirect_uri unmatch（登记了但对不上）
    没有 code 字段 = 到了正常的授权页，说明已登记
    """
    import re

    app_id = os.environ.get("FEISHU_APP_ID", "")
    if not app_id:
        return OAuthProbe(False, redirect_uri, None, "未配置 FEISHU_APP_ID")

    url = (
        "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
        f"?client_id={app_id}&response_type=code&redirect_uri={redirect_uri}&state=probe"
    )
    try:
        import httpx

        with httpx.Client(timeout=20) as c:
            resp = c.get(url, headers={"Accept": "text/html"})
    except Exception as exc:
        return OAuthProbe(False, redirect_uri, None, f"探测失败：{exc}")

    # 飞书的错误页把结果内嵌在 HTML 里的 JSON
    m = re.search(r'"code":(\d+),"http_code":\d+,"message":"([^"]+)"', resp.text)
    if m:
        code = int(m.group(1))
        reason = f"{code} — {m.group(2)}"
        if code == 20029:
            reason += (
                f"（回调地址 {redirect_uri} 没在飞书后台「安全设置 → 重定向 URL」登记）"
            )
        return OAuthProbe(False, redirect_uri, code, reason)
    return OAuthProbe(True, redirect_uri, None, "回调地址已登记，可以走飞书登录")


def probe_send(open_id: str, title: str, text: str) -> SendProbe:
    """真发一条消息（**有外部副作用**），用来验证链路是否真的通。

    与 check_health 的区别：check_health 只看配置（机器人能力、权限），
    但配置齐全不等于收件人可达 —— 可用范围没包含对方时，
    接口会返回 230013。只有真发一条才知道对方收不收得到。

    失败时把错误码翻成人话（_ERROR_HINTS），别让人对着数字猜。
    """
    from pmtool.services import notification_text

    try:
        notifier = build_notifier()
    except RuntimeError as exc:
        return SendProbe(False, None, None, str(exc))

    if isinstance(notifier, MockNotifier):
        notifier.send_to_user(open_id, title, text)
        return SendProbe(
            True,
            "mock",
            None,
            "当前是 mock 模式，没有真发（FEISHU_MOCK=1）",
        )

    try:
        message_id = notifier.send_to_user(open_id, title, text)
    except RuntimeError as exc:
        code = _extract_code(str(exc))
        return SendProbe(False, None, code, _explain_code(code) if code else str(exc))
    return SendProbe(True, message_id, 0, "已发出")


def _extract_code(message: str) -> int | None:
    """从异常消息里抠出错误码（'发送失败: 230013 — ...' → 230013）。"""
    head = message.split("—", 1)[0]
    for token in head.replace(":", " ").split():
        if token.isdigit() and len(token) >= 5:
            return int(token)
    return None


def check_health() -> FeishuHealth:
    """探测飞书接入状态（只读，不发消息）。

    为什么要这个：飞书的报错信息分散在三个地方 ——
    凭据错是换 token 失败、权限没批是 99991672、机器人能力没开是
    230006 / 11205。排障时每次手动拼一遍 curl 太慢，
    这个函数一次把三件事都问清楚。

    三个探测点都**不需要额外权限**：
    - `auth/v3/tenant_access_token/internal` → 凭据对不对
    - `application/v6/scopes` → 应用授权了哪些 API 权限
    - `bot/v3/info` → 机器人能力有没有生效（文档写明：启用并发布后才可用）
    """
    import httpx

    app_id = os.environ.get("FEISHU_APP_ID", "")
    app_secret = os.environ.get("FEISHU_APP_SECRET", "")
    problems: list[str] = []
    token_ok = False
    scopes: tuple[str, ...] = ()
    bot_ready = False
    bot_name: str | None = None
    bot_open_id: str | None = None

    if not app_id or not app_secret:
        return FeishuHealth(
            token_ok=False,
            scopes=(),
            bot_ready=False,
            bot_name=None,
            bot_open_id=None,
            message_ready=False,
            problems=("未配置 FEISHU_APP_ID / FEISHU_APP_SECRET",),
        )

    with httpx.Client(timeout=20) as c:
        tok_resp = c.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": app_id, "app_secret": app_secret},
        ).json()
        if tok_resp.get("code") != 0:
            problems.append(f"凭据无效：{tok_resp.get('msg')}")
        else:
            token_ok = True

        headers = {"Authorization": f"Bearer {tok_resp.get('tenant_access_token', '')}"}
        if token_ok:
            sc = c.get(
                "https://open.feishu.cn/open-apis/application/v6/scopes",
                headers=headers,
                params={"lang": "zh_cn"},
            ).json()
            if sc.get("code") == 0:
                scopes = tuple(
                    s.get("scope_name", "")
                    for s in sc.get("data", {}).get("scopes", [])
                    if s.get("grant_status") == 1
                )
            else:
                problems.append(f"读权限清单失败：{sc.get('msg')}")

            bot = c.get(
                "https://open.feishu.cn/open-apis/bot/v3/info", headers=headers
            ).json()
            if bot.get("code") == 0:
                bot_ready = True
                data = bot.get("bot", {}) or {}
                bot_name = data.get("bot_name") or data.get("app_name")
                bot_open_id = data.get("open_id")
            else:
                problems.append(
                    f"机器人能力未生效（{bot.get('code')} {bot.get('msg')}）："
                    "控制台「添加应用能力」加机器人，并创建版本发布"
                )

    message_ready = token_ok and bot_ready and "im:message:send_as_bot" in scopes
    if token_ok and not message_ready:
        if "im:message:send_as_bot" not in scopes:
            problems.append("缺少 API 权限 im:message:send_as_bot")

    return FeishuHealth(
        token_ok=token_ok,
        scopes=scopes,
        bot_ready=bot_ready,
        bot_name=bot_name,
        bot_open_id=bot_open_id,
        message_ready=message_ready,
        problems=tuple(problems),
    )


class Notifier(Protocol):
    def send_to_user(self, open_id: str, title: str, text: str) -> str:
        """发给指定用户（私聊）。返回消息 id。"""
        ...


class MockNotifier:
    """本地验证：不发网络，记录已发送。"""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.should_fail = False

    def send_to_user(self, open_id: str, title: str, text: str) -> str:
        if self.should_fail:
            raise RuntimeError("模拟发送失败（断网）")
        self.sent.append((open_id, title, text))
        return f"mock-msg-{len(self.sent)}"


class FeishuNotifier:
    """真实实现：用官方 SDK 的 `im.v1.message.create` 发私聊。凭据读环境变量。

    审计员指出两个真问题（已修）：
    1. 原先手写 httpx → 改为官方 SDK `lark_oapi`（与登录一致）
    2. 原先 `content` 用 f-string 拼 JSON，标题/正文里的引号会弄坏 JSON
       → 改用 `json.dumps` 生成合法 JSON
    """

    def __init__(self, app_id: str | None = None, app_secret: str | None = None, client=None):
        self.app_id = app_id or os.environ.get("FEISHU_APP_ID", "")
        self.app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET", "")
        if not self.app_id or not self.app_secret:
            raise RuntimeError(
                "缺少 FEISHU_APP_ID / FEISHU_APP_SECRET；本地验证请设 FEISHU_MOCK=1"
            )
        if client is None:
            import lark_oapi as lark

            client = (
                lark.Client.builder()
                .app_id(self.app_id)
                .app_secret(self.app_secret)
                # 与登录一致：SDK 需要 enable_set_token(True) 才能校验
                # 自定义 token 类型的请求
                .enable_set_token(True)
                .build()
            )
        self._client = client

    @staticmethod
    def build_content(title: str, text: str) -> str:
        """构造飞书 text 消息的 content（合法 JSON，不手拼引号）。"""
        return json.dumps({"text": f"{title}\n{text}"}, ensure_ascii=False)

    def send_to_user(self, open_id: str, title: str, text: str) -> str:
        from lark_oapi.api.im.v1 import (
            CreateMessageRequest,
            CreateMessageRequestBody,
        )

        req = (
            CreateMessageRequest.builder()
            .receive_id_type("open_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(open_id)
                .msg_type("text")
                .content(self.build_content(title, text))
                .build()
            )
            .build()
        )
        resp = self._client.im.v1.message.create(req)
        if not resp.success():
            raise RuntimeError(f"发送失败: {_explain_code(resp.code)}")
        return resp.data.message_id


def build_notifier() -> Notifier:
    if os.environ.get("FEISHU_MOCK", "1") == "1":
        return MockNotifier()
    return FeishuNotifier()


# ---------------------------------------------------------------------------
# 限频：同一用户 5 QPS（官方文档）
# ---------------------------------------------------------------------------
class RateLimiter:
    """滑动窗口限频：同一接收人在 1 秒内最多 N 条。

    单机 MVP 用内存窗口；多实例部署要换 Redis（方案已注明）。
    """

    def __init__(self, max_per_second: int = SAME_USER_QPS, clock=time.monotonic):
        self.max_per_second = max_per_second
        self._clock = clock
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        window = [t for t in self._hits.get(key, []) if now - t < 1.0]
        if len(window) >= self.max_per_second:
            self._hits[key] = window
            return False
        window.append(now)
        self._hits[key] = window
        return True


# ---------------------------------------------------------------------------
# 消费 outbox：重试 + 限频 + 降级
# ---------------------------------------------------------------------------
@dataclass
class DispatchReport:
    sent: int = 0
    skipped: int = 0
    failed: int = 0
    deferred: int = 0
    fallback_todos: list[str] = field(default_factory=list)


def dispatch_outbox(
    session: Session,
    notifier: Notifier,
    limiter: RateLimiter | None = None,
    max_batch: int = 100,
    now: float | None = None,
    routes: dict[str, EventRoute] | None = None,
) -> DispatchReport:
    """消费待发 outbox：限频 + 重试 + 降级。

    - 幂等：outbox 有唯一幂等键，重复调度不会重复发。
    - 限频：同一 open_id 一秒内超过 5 条 → 留到下一轮（deferred）。
    - 重试：attempts 按 outbox 行计数（一轮算一次），超过 MAX_ATTEMPTS
      标记失败并产出一条系统内待办（fallback_todo），保证「不丢」。
    - routes：可传自定义的事件→接收人映射；不传用 DEFAULT_ROUTES。
    """
    limiter = limiter or RateLimiter()
    report = DispatchReport()

    pending = (
        session.query(NotificationOutbox)
        .filter(NotificationOutbox.status == "待发")
        .order_by(NotificationOutbox.created_at)
        .limit(max_batch)
        .all()
    )

    for out in pending:
        payload_text = out.payload or "{}"
        import json

        try:
            payload = json.loads(payload_text)
        except Exception:
            payload = {}

        recipients = resolve_recipients(session, out.event_type, payload, routes=routes)
        if not recipients:
            # 没有可通知对象：标记跳过（不是失败），但留下记录
            out.status = "已跳过"
            out.last_error = "没有可用接收人（open_id 映射缺失或在职人员为空）"
            report.skipped += 1
            report.fallback_todos.append(out.id)
            continue

        title = notification_text.render_title(out.event_type)
        body = notification_text.render_body(
            out.event_type, payload, _render_context(session, payload, out.event_type)
        )

        delivered = 0
        row_failed = False
        for user in recipients:
            if not user.feishu_open_id:
                # open_id 映射缺失 → 降级为系统内待办，不让整条通知丢
                out.last_error = f"用户 {user.name} 缺 feishu_open_id"
                report.fallback_todos.append(out.id)
                continue
            if not limiter.allow(user.feishu_open_id):
                report.deferred += 1
                continue
            try:
                message_id = notifier.send_to_user(user.feishu_open_id, title, body)
                delivered += 1
                report.sent += 1
                # 记下飞书的 message_id：出问题时能直接拿它去飞书后台查这条消息
                if message_id:
                    out.feishu_message_id = (
                        f"{user.name}:{message_id}"
                        if out.feishu_message_id
                        else message_id
                    )
            except Exception as exc:  # 断网 / 限频 / 机器人被移出群
                row_failed = True
                out.last_error = str(exc)[:500]
                report.failed += 1

        if row_failed:
            # 重试按「轮」计数：一次调度里所有收件人都失败算 1 次
            out.attempts += 1
            # 告警 lead（T4 验收标准）：投递失败要让 lead 知道
            enqueue_alert(
                session,
                out.id,
                out.last_error or "通知投递失败",
                failed_event_type=out.event_type,
            )

        if delivered > 0:
            out.status = "已发"
            out.sent_at = out.sent_at or __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            )
        elif out.attempts >= MAX_ATTEMPTS:
            out.status = "失败"
            report.fallback_todos.append(out.id)
            # 彻底失败（重试用尽）同样告警 lead
            enqueue_alert(
                session,
                out.id,
                out.last_error or "通知重试耗尽仍失败",
                failed_event_type=out.event_type,
            )
        # 否则保持「待发」，下一轮重试

    return report
