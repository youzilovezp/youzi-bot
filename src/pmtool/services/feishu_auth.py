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


class FeishuAuthBackend(Protocol):
    """飞书 OAuth 的接口。两个实现：真实（官方 SDK）与 mock（本地验证）。"""

    def authorize_url(self, state: str, redirect_uri: str) -> str: ...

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
                .build()
            )
        self._client = client

    def authorize_url(self, state: str, redirect_uri: str) -> str:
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
    """本地验证：code 直接当作 open_id，无需网络。"""

    def __init__(self) -> None:
        self.used_codes: set[str] = set()

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        # mock 直接回跳到 redirect_uri
        return f"{redirect_uri}?code=mock-open-id&state={state}"

    def exchange_code(self, code: str, redirect_uri: str) -> FeishuUser:
        if code in self.used_codes:
            # 官方文档：code 只能使用一次
            raise LoginError("code 已使用过（一次性）")
        self.used_codes.add(code)
        return FeishuUser(open_id=code, name=f"mock-{code[:8]}")


def build_backend() -> FeishuAuthBackend:
    """按环境决定用真实还是 mock。"""
    if os.environ.get("FEISHU_MOCK", "1") == "1":
        return MockAuthBackend()
    return SdkAuthBackend()


# ---------------------------------------------------------------------------
# 登录流程编排（与 HTTP 解耦，便于测试）
# ---------------------------------------------------------------------------
def start_login(backend: FeishuAuthBackend, redirect_uri: str) -> tuple[str, str]:
    """返回 (authorize_url, state)。state 必须存起来供回调校验。"""
    state = secrets.token_urlsafe(16)
    return backend.authorize_url(state, redirect_uri), state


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
    """
    # 防 CSRF：state 必须一致（官方文档要求）
    if not state_from_callback or state_from_callback != expected_state:
        raise StateMismatch("state 不匹配，拒绝登录")

    feishu_user = backend.exchange_code(code, redirect_uri)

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
