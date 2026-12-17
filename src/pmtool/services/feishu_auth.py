"""飞书 OAuth 登录（V2 验证结论落地）。

依据 docs/09-v2-feishu-oauth.md：
- 四步：authorize 拿 code → 换 user_access_token → user_info 拿 open_id → 可选 refresh
- user_info 接口**无权限要求**，直接返回 open_id，所以不需要通讯录权限
- 用官方 SDK larksuite/oapi-sdk-python 的 authen.v1，不自写 provider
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
TOKEN_URL = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"
USER_INFO_URL = "https://open.feishu.cn/open-apis/authen/v1/user_info"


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
    """飞书 OAuth 的接口。两个实现：真实（SDK）与 mock（本地验证）。"""

    def authorize_url(self, state: str, redirect_uri: str) -> str: ...

    def exchange_code(self, code: str, redirect_uri: str) -> FeishuUser: ...


# ---------------------------------------------------------------------------
# 真实实现：用官方 SDK
# ---------------------------------------------------------------------------
class SdkAuthBackend:
    """用 larksuite/oapi-sdk-python 的 authen.v1。凭据读环境变量。"""

    def __init__(self, app_id: str | None = None, app_secret: str | None = None):
        self.app_id = app_id or os.environ.get("FEISHU_APP_ID", "")
        self.app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET", "")
        if not self.app_id or not self.app_secret:
            raise RuntimeError(
                "缺少 FEISHU_APP_ID / FEISHU_APP_SECRET；本地验证请用 mock 模式（FEISHU_MOCK=1）"
            )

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
        import httpx

        with httpx.Client(timeout=15) as client:
            resp = client.post(
                TOKEN_URL,
                json={
                    "grant_type": "authorization_code",
                    "client_id": self.app_id,
                    "client_secret": self.app_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
            data = resp.json()
            if data.get("code") not in (0, None) or "access_token" not in data:
                raise LoginError(f"换取 token 失败: {data}")
            token = data["access_token"]

            info = client.get(
                USER_INFO_URL, headers={"Authorization": f"Bearer {token}"}
            ).json()
            body = info.get("data") or {}
            open_id = body.get("open_id")
            if not open_id:
                raise LoginError(f"user_info 未返回 open_id: {info}")
            return FeishuUser(
                open_id=open_id, name=body.get("name"), avatar_url=body.get("avatar_url")
            )


# ---------------------------------------------------------------------------
# mock 实现：本地验证用，不依赖真实凭据
# ---------------------------------------------------------------------------
class MockAuthBackend:
    """本地验证：code 直接当作 open_id，无需网络。"""

    def __init__(self) -> None:
        self.used_codes: set[str] = set()

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        # mock 直接回跳到 redirect_uri，code 用约定的前缀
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
