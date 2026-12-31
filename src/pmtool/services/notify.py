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

from pmtool.models import FollowUp, NotificationOutbox, Project, User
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


# 产品口径：**只在指派时通知被指派的人本人**（见 notification_events 的说明）。
# 这里的路由因此都是「指名到人」，不再有按角色广播。
DEFAULT_ROUTES: dict[str, EventRoute] = {
    # 指派研发接手项目 → 只通知被指派的研发本人（payload 里带 dev_id）
    "dev.assigned": EventRoute(),
    # 指派工单负责人 → 只通知被指派的负责人本人（payload 里带 assignee_id）
    "follow_up.assigned": EventRoute(),
    # 投递失败告警 → 只给管理员（系统告警，给运维看的）
    "system.notify_failed": EventRoute(roles=("admin",)),
}


def resolve_recipients(
    session: Session,
    event_type: str,
    payload: dict,
    routes: dict[str, EventRoute] | None = None,
) -> list[User]:
    """按映射表找出接收人。返回去重后的 User 列表。

    规则：
    - 路由见 DEFAULT_ROUTES；调用方可传入自定义 routes 覆盖。
    - 指派类事件指名到人（payload 里的 dev_id / assignee_id）；同一个人只发一次。
    - 没有路由的事件不发给任何人。
    """
    table = routes or DEFAULT_ROUTES
    route = table.get(event_type)
    if route is None:
        return []
    recipients: dict[str, User] = {}

    def add(u: User | None) -> None:
        if u is not None and u.active:
            recipients[u.id] = u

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

    # 指派类事件：只通知被指派的那个人（payload 里带他的 user id）
    if event_type == "dev.assigned":
        add(session.get(User, payload.get("dev_id")))
    if event_type == "follow_up.assigned":
        add(session.get(User, payload.get("assignee_id")))

    return list(recipients.values())


# ---------------------------------------------------------------------------
# 指派通知（产品口径里唯一会发出去的两类事件之一）
# ---------------------------------------------------------------------------
def enqueue_follow_up_assigned(session: Session, fu: FollowUp, actor_id: str | None) -> None:
    """把一张工单指派给某个人时落一条通知；指派给自己不发。

    在通知这件事上「指派」只有两种：项目指派研发（dev.assigned）、
    工单指派负责人（这条）。其余状态变化都不发通知。
    """
    if not fu.assignee_id or fu.assignee_id == actor_id:
        return
    from pmtool.services.commands_base import enqueue_notice

    payload = json.dumps(
        {
            "follow_up_id": fu.id,
            "code": fu.code,
            "project_id": fu.project_id,
            "assignee_id": fu.assignee_id,
            "severity": fu.severity,
            # 发件人：通知页是每个人自己的记录（收到的 + 发出的），
            # 没这个字段就分不出哪条是我指派的
            "actor_id": actor_id,
        },
        ensure_ascii=False,
    )
    enqueue_notice(session, "follow_up.assigned", fu.id, payload)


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

    # 被指派的研发（「发出的」视角正文要写「指派给了 xxx」）
    dev_id = payload.get("dev_id")
    if dev_id:
        dev = session.get(User, dev_id)
        if dev:
            ctx["users"][dev.id] = dev.name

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
    from pmtool.services import notification_events as events_svc

    if failed_event_type == events_svc.ALERT_EVENT_TYPE:
        return False

    key = f"{events_svc.ALERT_EVENT_TYPE}:{failed_outbox_id}"
    exists = (
        session.query(NotificationOutbox)
        .filter(NotificationOutbox.idempotency_key == key)
        .first()
    )
    if exists is not None:
        return False

    out = NotificationOutbox(
        event_type=events_svc.ALERT_EVENT_TYPE,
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
    99992351: "这个人的飞书账号填错了或没填（去「人员」页查他的飞书账号）",
    99991672: "应用缺少所需权限（检查权限清单与已发布版本）",
}

# 表格里放不下上面的长说明（那一列只有两百来像素）。
# 这份是**短版**：只说「是什么问题」，下一步该点哪里留在 title 的完整说明里。
# 两版都要有 —— 长版是可照着做的排查步骤，短版是能一眼扫完的一句话。
_ERROR_HINTS_SHORT: dict[int, str] = {
    230006: "未启用机器人能力",
    11205: "没有机器人能力",
    230013: "用户不在可用范围",
    230020: "机器人不在群里",
    99992351: "飞书账号填错了",
    99991672: "缺少所需权限",
}


def _explain_code(code: int | None) -> str:
    """错误码 → 能直接照着做的说明。

    界面上的「失败原因」是给人看的：只显示 230006 没人知道该干嘛。
    """
    hint = _ERROR_HINTS.get(code)
    if hint:
        return f"{code} — {hint}"
    return f"{code} — 见飞书开放平台文档"


def _explain_code_short(code: int | None) -> str:
    """错误码 → 一句话短版（表格里用）。

    长版要照着做，几十个字；表格那列只有两百来像素，塞不下就只剩省略号。
    短版只回答「是什么问题」，下一步该点哪里留给长版（前端拿去做 title）。
    """
    if code is None:
        return ""
    hint = _ERROR_HINTS_SHORT.get(code)
    if hint:
        return f"{code} · {hint}"
    return f"{code} · 见飞书开放平台文档"


def short_error_hint(raw: str | None) -> str:
    """把存库的失败原因（长版）压成表格能放下的一句话。

    存的是「发送失败: 99992351 — 这个人的飞书账号填错了或没填（去「人员」页查他的飞书账号）」，
    前端只显示「99992351 · 飞书账号填错了」，完整说明仍在 title 里。

    只有**飞书自己的错误码**才走短版：别的原因（缺接收人、缺 open_id、
    任意异常）原样给出 —— 那些文本里可能带数字（用户 id、端口号），
    误当成错误码会把真正的失败原因丢掉。
    """
    text = str(raw or "")
    if not text:
        return ""
    if "发送失败" not in text:
        return text
    code = _extract_code(text)
    short = _explain_code_short(code)
    if short:
        return short
    # 不是飞书错误码（自己拼的文案），原样给出
    return text.replace("发送失败:", "").replace("发送失败：", "").strip()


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
            # 发成功了就把上次失败的原因清掉：last_error 说的是「这条没发出去」，
            # 留着它会出现「状态=已发 但失败原因还挂着」的自相矛盾（实测踩到过：
            # 飞书账号填错导致所有通知发不出去，后来账号修好重试成功，
            # 记录变成「已发」却还带着旧的失败原因）。
            # 有人失败过就留着 —— 那时它仍是有效信息。
            if not row_failed:
                out.last_error = None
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
