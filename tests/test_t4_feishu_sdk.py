"""飞书 SDK 调用链测试（stub 传输层，验证真实调用序列）。

审计员指出：之前的测试只 grep 源码字符串，SDK 调用链根本没跑过，
所以 `enable_set_token(True)` 缺失这种致命错误能过 CI。

这里用 monkeypatch 替掉 `lark_oapi.core.http.Transport.execute`，
让 SDK 走完整 verify → token 管理 → 序列化 → 解析 的真实路径，
只把最后的 HTTP 发出去换成假响应。
"""

from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from lark_oapi.core.http import Transport  # noqa: E402
from lark_oapi.core.model import RawResponse  # noqa: E402

from pmtool.services import feishu_auth, notify  # noqa: E402


def _body_dict(body):
    """把 SDK 的请求体对象拆成属性 dict（可能是 dict，也可能是带 __dict__ 的对象）。"""
    if body is None:
        return None
    if isinstance(body, dict):
        return body
    if hasattr(body, "__dict__"):
        return dict(vars(body))
    return None


class FakeFeishu:
    """假飞书后端：按 URI 返回不同响应，并记录所有调用。"""

    def __init__(self, *, app_token="app-tok", user_token="u-tok",
                 open_id="ou_abc", name="测试用户", fail_uri=None):
        self.calls: list[dict] = []
        self.app_token = app_token
        self.user_token = user_token
        self.open_id = open_id
        self.name = name
        self.fail_uri = fail_uri

    def install(self, monkeypatch):
        monkeypatch.setattr(Transport, "execute", staticmethod(self._execute))

    def _execute(self, conf, req, option=None):
        uri = req.uri
        self.calls.append(
            {
                "uri": uri,
                "user_access_token": getattr(option, "user_access_token", None),
                "app_access_token": getattr(option, "app_access_token", None),
                "tenant_access_token": getattr(option, "tenant_access_token", None),
                "body": _body_dict(req.body),
                "method": req.http_method.name if req.http_method else None,
            }
        )
        resp = RawResponse()
        resp.headers = {}

        if self.fail_uri and self.fail_uri in uri:
            resp.status_code = 400
            resp.content = json.dumps(
                {"code": 99991663, "msg": "token 无效"}
            ).encode()
            return resp

        resp.status_code = 200
        if "app_access_token" in uri:
            body = {
                "code": 0,
                "msg": "ok",
                "app_access_token": self.app_token,
                "expire": 7200,
            }
        elif "tenant_access_token" in uri:
            body = {
                "code": 0,
                "msg": "ok",
                "tenant_access_token": "t-tok",
                "expire": 7200,
            }
        elif "authen/v1/access_token" in uri:
            body = {
                "code": 0,
                "msg": "ok",
                "data": {
                    "access_token": self.user_token,
                    "code": 0,
                    "expire": 7200,
                    "refresh_expires_in": 0,
                },
            }
        elif "authen/v1/user_info" in uri:
            body = {
                "code": 0,
                "msg": "ok",
                "data": {
                    "open_id": self.open_id,
                    "name": self.name,
                    "avatar_url": "https://example.com/a.png",
                },
            }
        elif "im/v1/messages" in uri:
            body = {
                "code": 0,
                "msg": "ok",
                "data": {"message_id": "om_fake_1"},
            }
        else:
            body = {"code": 0, "msg": "ok", "data": {}}
        resp.content = json.dumps(body).encode()
        return resp


def _clear_lark_token_cache():
    """SDK 的 token 有进程内缓存，测试间要清掉避免互相污染。"""
    from lark_oapi.core.token.manager import TokenManager

    cache = TokenManager.cache
    if hasattr(cache, "clear"):
        cache.clear()


# ---------------------------------------------------------------------------
# 登录：SdkAuthBackend 真实调用链
# ---------------------------------------------------------------------------
def test_sdk_auth_exchange_code_runs_full_chain(monkeypatch):
    """SdkAuthBackend.exchange_code 必须能跑通（enable_set_token 修复回归）。

    审计员复现的失败：NoAuthorizationException: need enable set token。
    """
    _clear_lark_token_cache()
    fake = FakeFeishu(open_id="ou_from_sdk", name="张三")
    fake.install(monkeypatch)

    backend = feishu_auth.SdkAuthBackend(app_id="cid", app_secret="sec")
    user = backend.exchange_code("code-1", "http://localhost/cb")

    assert user.open_id == "ou_from_sdk"
    assert user.name == "张三"

    # 调用序列：拿 app token → 换 user token → 拿 user_info
    uris = [c["uri"] for c in fake.calls]
    assert any("app_access_token" in u for u in uris), uris
    assert any("authen/v1/access_token" in u for u in uris), uris
    assert any("authen/v1/user_info" in u for u in uris), uris

    # user_info 必须带 user_access_token
    info_calls = [c for c in fake.calls if "user_info" in c["uri"]]
    assert info_calls and info_calls[0]["user_access_token"] == "u-tok"


def test_sdk_auth_client_has_enable_set_token(monkeypatch):
    """client 必须开 enable_set_token，否则 USER 类型的接口会直接抛异常。"""
    backend = feishu_auth.SdkAuthBackend(app_id="cid", app_secret="sec")
    assert backend._client.config.enable_set_token is True


def test_sdk_auth_authorize_url_contains_required_params():
    backend = feishu_auth.SdkAuthBackend(app_id="cid", app_secret="sec")
    url = backend.authorize_url("st-1", "http://localhost/api/auth/feishu/callback")
    assert url.startswith(feishu_auth.AUTHORIZE_URL)
    assert "client_id=cid" in url
    assert "response_type=code" in url
    assert "state=st-1" in url
    # 绝对地址（重定向 URL 须先在飞书后台登记）
    assert "redirect_uri=http" in url


def test_sdk_auth_raises_login_error_on_api_failure(monkeypatch):
    _clear_lark_token_cache()
    fake = FakeFeishu(fail_uri="authen/v1/access_token")
    fake.install(monkeypatch)

    backend = feishu_auth.SdkAuthBackend(app_id="cid", app_secret="sec")
    with pytest.raises(feishu_auth.LoginError):
        backend.exchange_code("bad-code", "http://localhost/cb")


def test_sdk_auth_missing_open_id_raises(monkeypatch):
    _clear_lark_token_cache()
    fake = FakeFeishu(open_id="")
    fake.install(monkeypatch)

    backend = feishu_auth.SdkAuthBackend(app_id="cid", app_secret="sec")
    with pytest.raises(feishu_auth.LoginError):
        backend.exchange_code("code-x", "http://localhost/cb")


# ---------------------------------------------------------------------------
# 通知：FeishuNotifier 真实调用链
# ---------------------------------------------------------------------------
def test_sdk_notifier_send_runs_full_chain(monkeypatch):
    """FeishuNotifier.send_to_user 必须能跑通，且 content 是合法 JSON。"""
    _clear_lark_token_cache()
    fake = FakeFeishu()
    fake.install(monkeypatch)

    notifier = notify.FeishuNotifier(app_id="cid", app_secret="sec")
    msg_id = notifier.send_to_user("ou_target", "标题", "正文")
    assert msg_id == "om_fake_1"

    # 必须调了 im/v1/messages
    msg_calls = [c for c in fake.calls if "im/v1/messages" in c["uri"]]
    assert msg_calls, [c["uri"] for c in fake.calls]

    # tenant_access_token 被带上（发消息用应用身份）
    assert msg_calls[0]["tenant_access_token"] == "t-tok"

    # content 必须是合法 JSON（含中文标题也不坏）
    body = msg_calls[0]["body"]
    assert body is not None
    content = json.loads(body["content"])
    assert "标题" in content["text"]
    assert body["msg_type"] == "text"
    assert body["receive_id"] == "ou_target"


def test_sdk_notifier_content_escapes_quotes():
    """标题里带引号/大括号也不能弄坏 content JSON。"""
    content = notify.FeishuNotifier.build_content('含"引号"标题', '正文 {"a":1}')
    parsed = json.loads(content)
    assert '含"引号"标题' in parsed["text"]


def test_sdk_notifier_raises_on_api_failure(monkeypatch):
    _clear_lark_token_cache()
    fake = FakeFeishu(fail_uri="im/v1/messages")
    fake.install(monkeypatch)

    notifier = notify.FeishuNotifier(app_id="cid", app_secret="sec")
    with pytest.raises(RuntimeError):
        notifier.send_to_user("ou_target", "标题", "正文")


def test_sdk_notifier_client_has_enable_set_token():
    notifier = notify.FeishuNotifier(app_id="cid", app_secret="sec")
    assert notifier._client.config.enable_set_token is True


# ---------------------------------------------------------------------------
# 凭据读环境变量（不是硬编码）
# ---------------------------------------------------------------------------
def test_sdk_clients_read_credentials_from_env(monkeypatch):
    monkeypatch.setenv("FEISHU_APP_ID", "cli_env_id")
    monkeypatch.setenv("FEISHU_APP_SECRET", "env_secret")
    auth = feishu_auth.SdkAuthBackend()
    notifier = notify.FeishuNotifier()
    assert auth.app_id == "cli_env_id"
    assert notifier.app_id == "cli_env_id"
    assert auth._client.config.app_id == "cli_env_id"
