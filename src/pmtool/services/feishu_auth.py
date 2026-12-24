"""飞书 OAuth 登录（V2 验证结论落地）。

依据 docs/09-v2-feishu-oauth.md：
- 四步：authorize 拿 code → 换 user_access_token → user_info 拿 open_id
- user_info 接口**无权限要求**，直接返回 open_id，所以不需要通讯录权限
- 用官方 SDK `larksuite/oapi-sdk-python` 的 `authen.v1`（**不手写 HTTP**）
- 白名单建号制：只有 user 表里已存在的 open_id 才能登录
- 不申请 offline_access，不持有飞书 token
- 四个必踩坑：重定向 URL 先登记 / code 5 分钟一次性 / state 必须校验 / 有效期不硬编码

本地无凭据时用 mock 模式（FEISHU_MOCK=1），凭据全读环境变量。
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from pmtool.models import User

AUTHORIZE_URL = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"


class LoginError(Exception):
    """登录失败。"""


class NotWhitelisted(LoginError):
    """open_id 不在白名单（user 表里没有）。"""


class StateMismatch(LoginError):
    """state 校验失败（防 CSRF）。"""


@dataclass(frozen=True)
class FeishuUser:
    open_id: str
    name: str | None = None
    avatar_url: str | None = None
    # 仅本地 mock 用：直接指定要落到的库里那个用户（绕过 open_id 白名单匹配）。
    # 真实飞书登录不会填这个字段 —— 真实链路必须按 open_id 查白名单。
    user_id: str | None = None


@dataclass(frozen=True)
class MockIdentity:
    """本地 mock 登录要落到的身份。

    为什么需要它：mock 模式下没有真的飞书账号，而库里唯一稳定的身份键是
    `users.id`；`feishu_open_id` 对迁移预置的 admin 是 NULL（它本来就不用飞书登录）。
    所以 mock 直接按 user_id 落位，不再要求库里存在某个 open_id。
    """

    user_id: str
    open_id: str = ""


class FeishuAuthBackend(Protocol):
    """飞书 OAuth 的接口。两个实现：真实（官方 SDK）与 mock（本地验证）。"""

    def authorize_url(
        self, state: str, redirect_uri: str, as_open_id: str | None = None
    ) -> str: ...

    def exchange_code(self, code: str, redirect_uri: str) -> FeishuUser: ...


# ---------------------------------------------------------------------------
# 真实实现：用官方 SDK 的 authen.v1（不手写 HTTP）
# ---------------------------------------------------------------------------
class SdkAuthBackend:
    """用 `lark_oapi` 的 `authen.v1`（`access_token` + `user_info`）。凭据读环境变量。

    流程（对应 docs/09 的四步）：
      1. authorize_url：浏览器跳到飞书授权页（scope 留空，登录不需要通讯录权限）
      2. access_token：拿 code 换 user_access_token
      3. user_info：用 user_access_token 拿 open_id / name / avatar_url
    """

    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        client=None,
    ):
        self.app_id = app_id or os.environ.get("FEISHU_APP_ID", "")
        self.app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET", "")
        if not self.app_id or not self.app_secret:
            raise RuntimeError(
                "缺少 FEISHU_APP_ID / FEISHU_APP_SECRET；本地验证请用 mock 模式（FEISHU_MOCK=1）"
            )
        if client is None:
            import lark_oapi as lark

            client = (
                lark.Client.builder()
                .app_id(self.app_id)
                .app_secret(self.app_secret)
                # 必需：SDK 的 verify() 在 AccessTokenType.USER 分支里
                # 硬要求 enable_set_token(True)，否则直接抛
                # NoAuthorizationException("need enable set token")（审计员实测）
                .enable_set_token(True)
                .build()
            )
        self._client = client

    def authorize_url(
        self, state: str, redirect_uri: str, as_open_id: str | None = None
    ) -> str:
        # 官方文档：scope 可留空（登录不需要通讯录权限），state 必须带并校验
        params = {
            "client_id": self.app_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str) -> FeishuUser:
        """用官方 SDK 换 token 并取 user_info（不手写 HTTP）。"""
        from lark_oapi.api.authen.v1 import (
            CreateAccessTokenRequest,
            CreateAccessTokenRequestBody,
            GetUserInfoRequest,
        )
        from lark_oapi.core.model import RequestOption

        # 1) code -> user_access_token
        token_req = (
            CreateAccessTokenRequest.builder()
            .request_body(
                CreateAccessTokenRequestBody.builder()
                .grant_type("authorization_code")
                .code(code)
                .build()
            )
            .build()
        )
        token_resp = self._client.authen.v1.access_token.create(token_req)
        if not token_resp.success():
            raise LoginError(
                f"换取 user_access_token 失败: code={token_resp.code} msg={token_resp.msg}"
            )
        user_access_token = token_resp.data.access_token

        # 2) user_info -> open_id / name / avatar（无权限要求）
        info_req = GetUserInfoRequest.builder().build()
        option = (
            RequestOption.builder().user_access_token(user_access_token).build()
        )
        info_resp = self._client.authen.v1.user_info.get(info_req, option)
        if not info_resp.success():
            raise LoginError(
                f"user_info 失败: code={info_resp.code} msg={info_resp.msg}"
            )
        body = info_resp.data
        open_id = getattr(body, "open_id", None)
        if not open_id:
            raise LoginError("user_info 未返回 open_id")
        return FeishuUser(
            open_id=open_id,
            name=getattr(body, "name", None),
            avatar_url=getattr(body, "avatar_url", None),
        )


# ---------------------------------------------------------------------------
# mock 实现：本地验证用，不依赖真实凭据
# ---------------------------------------------------------------------------
class MockAuthBackend:
    """本地验证：code 是一次性的随机串，映射到本地身份（无需网络）。

    为什么不能拿 open_id 直接当 code：官方文档 code 是一次性的，
    同一个 open_id 第二次登录就会被当成「code 已使用过」而登录失败
    （审计员发现的真实 bug）。

    **默认身份由库推导，不用魔法常量。**
    之前这里硬编码 `mock-open-id`，于是「不带 as_user 的 mock 登录」只有在
    库里恰好有一个 open_id 叫 `mock-open-id` 的用户时才登得上。那个值靠
    种子脚本把 admin 的 open_id 改写成 `mock-open-id` 来凑（scripts/ui_full_seed.py），
    耦合极脆：重建库、跑别的 seed、或迁移覆盖了 admin 的 open_id，
    登录就必 403「open_id mock-open-id 不在白名单」（本仓库反复复发过）。

    现在身份由注入的 `resolve_identity` 从库里解析（见 `resolve_mock_identity`）：
      1. 调用方指定的 `as_user`（可以是 open_id，也可以是 username）；
      2. `MOCK_FEISHU_OPEN_ID` 环境变量；
      3. 迁移预置的 `admin` 账号（本地一定存在的那个 lead）。

    解析函数需要 DB，所以由 app 层注入。
    """

    def __init__(self, resolve_identity=None) -> None:
        self.used_codes: set[str] = set()
        # 未领取的一次性 code → MockIdentity
        self._pending: dict[str, MockIdentity] = {}
        # 库内解析身份的函数（无 session 时为 None）。
        # 是公开属性：app 层在拿到 DB 之后可以补注入。
        self.resolve_identity = resolve_identity

    def _identity_for(self, as_user: str | None) -> MockIdentity | None:
        """决定这次登录以谁的身份落地。

        没有解析器时（backend 单独用，不在 app 里），as_user 就当成 open_id
        直接用 —— 那是 backend 层的老语义，不依赖库。
        """
        if self.resolve_identity is None:
            if as_user:
                return MockIdentity(user_id="", open_id=as_user)
            return None
        try:
            return self.resolve_identity(as_user)
        except Exception:
            # 解析失败不该把登录请求变成 500；退回「不可用」，
            # 回调会给出可读提示而不是白屏 500。
            return None

    def authorize_url(
        self, state: str, redirect_uri: str, as_open_id: str | None = None
    ) -> str:
        # mock 直接回跳到 redirect_uri；可用 as_user 指定以谁的身份登录
        # （自测/试运行用：/api/auth/feishu/login?as_user=ou_me_pm 或 admin）
        identity = self._identity_for(as_open_id)
        code = secrets.token_urlsafe(12)
        self._pending[code] = identity or MockIdentity(user_id="", open_id="")
        return f"{redirect_uri}?code={code}&state={state}"

    def exchange_code(self, code: str, redirect_uri: str) -> FeishuUser:
        if code in self.used_codes:
            # 官方文档：code 只能使用一次
            raise LoginError("code 已使用过（一次性）")
        if code not in self._pending:
            raise LoginError(f"未知 code: {code}")
        self.used_codes.add(code)
        identity = self._pending.pop(code)
        if not identity.user_id and not identity.open_id:
            raise LoginError(
                "本地 mock 登录身份未配置：库里找不到可用的 mock 身份。"
                "请设 MOCK_FEISHU_OPEN_ID，或在设置页填 open_id 后登录"
            )
        return FeishuUser(
            open_id=identity.open_id,
            name=f"mock-{identity.open_id[:8]}" if identity.open_id else None,
            user_id=identity.user_id or None,
        )


def build_backend(resolve_identity=None) -> FeishuAuthBackend:
    """按环境决定用真实还是 mock。

    resolve_identity：给 mock 用，从库里解析「本地登录身份」的回调。
    """
    if os.environ.get("FEISHU_MOCK", "1") == "1":
        return MockAuthBackend(resolve_identity=resolve_identity)
    return SdkAuthBackend()


def resolve_mock_identity(session: Session, as_user: str | None = None) -> MockIdentity | None:
    """从库里解析「本地 mock 登录」该落到哪个用户。

    as_user 优先（自测指定身份），可以是 open_id 或 username；都没给时按
    下面的顺序回落：

      1. `MOCK_FEISHU_OPEN_ID` 环境变量指定的 open_id；
      2. 迁移 `b5c8d1f2a7e4_add_password_login` 预置的 `admin` 账号
         （本地一定存在的那个 lead，且它的 feishu_open_id 可能是 NULL ——
         它本来就不用飞书登录，所以这里按 **用户 id** 落位）。

    **按用户 id 落位是关键**：早先的做法要求库里存在某个特定的 open_id，
    靠 seed 脚本改写 admin 的 open_id 来凑 —— 一重建库就复发（403 白名单）。
    现在不依赖任何 open_id 字面量，任意库都能对上号。
    """
    def _by_user(user: User) -> MockIdentity:
        return MockIdentity(user_id=user.id, open_id=user.feishu_open_id or "")

    if as_user:
        as_user = as_user.strip()
        user = (
            session.query(User)
            .filter((User.feishu_open_id == as_user) | (User.username == as_user))
            .one_or_none()
        )
        if user is not None:
            return _by_user(user)
        # 指定了但找不到：不再硬编码魔法 open_id，交给回调报「不在白名单」
        return MockIdentity(user_id="", open_id=as_user)

    env_open_id = os.environ.get("MOCK_FEISHU_OPEN_ID", "").strip()
    if env_open_id:
        user = (
            session.query(User)
            .filter(User.feishu_open_id == env_open_id)
            .one_or_none()
        )
        if user is not None:
            return _by_user(user)
        return MockIdentity(user_id="", open_id=env_open_id)

    admin = (
        session.query(User)
        .filter(User.username == "admin")
        .one_or_none()
    )
    if admin is not None:
        return _by_user(admin)

    # 没有 admin（自定义库）：退到唯一一个管理员，再退到唯一用户
    admins = (
        session.query(User)
        .filter(User.role == "admin", User.active.is_(True))
        .order_by(User.created_at)
        .all()
    )
    if len(admins) == 1:
        return _by_user(admins[0])

    all_users = session.query(User).order_by(User.created_at).all()
    if len(all_users) == 1:
        return _by_user(all_users[0])
    return None


# ---------------------------------------------------------------------------
# 登录流程编排（与 HTTP 解耦，便于测试）
# ---------------------------------------------------------------------------
def start_login(
    backend: FeishuAuthBackend,
    redirect_uri: str,
    as_open_id: str | None = None,
) -> tuple[str, str]:
    """返回 (authorize_url, state)。state 必须存起来供回调校验。

    as_open_id 只在 mock 模式生效（指定以哪个已录入成员的身份登录）。
    """
    state = secrets.token_urlsafe(16)
    return backend.authorize_url(state, redirect_uri, as_open_id), state


def complete_login(
    session: Session,
    backend: FeishuAuthBackend,
    code: str,
    redirect_uri: str,
    state_from_callback: str,
    expected_state: str,
) -> User:
    """完成登录：校验 state → 换 token → 拿 open_id → 白名单查 user。

    白名单制：user 表里没有的 open_id 直接拒绝（不自动建号）。

    mock 模式例外：mock backend 会直接带上库里那个用户的 id（`user_id`），
    按 id 落位即可 —— 不再要求库里存在某个特定的 open_id 字面量。
    """
    # 防 CSRF：state 必须一致（官方文档要求）
    if not state_from_callback or state_from_callback != expected_state:
        raise StateMismatch("state 不匹配，拒绝登录")

    feishu_user = backend.exchange_code(code, redirect_uri)

    # mock 路径：backend 已经解析出库里那个用户，直接按 id 落位
    if feishu_user.user_id:
        user = (
            session.query(User).filter(User.id == feishu_user.user_id).one_or_none()
        )
        if user is None:
            raise NotWhitelisted("本地 mock 身份对应的用户已不存在，请重新登录")
    else:
        user = (
            session.query(User)
            .filter(User.feishu_open_id == feishu_user.open_id)
            .one_or_none()
        )
    if user is None:
        raise NotWhitelisted(
            f"open_id {feishu_user.open_id} 不在白名单（请 PM 预先录入该成员）"
        )
    if not user.active:
        raise LoginError(f"用户 {user.name} 已停用")
    return user
