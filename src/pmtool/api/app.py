"""应用装配：FastAPI app + 登录路由（飞书 OAuth）+ outbox 定时消费。"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session, router as pm_router
from pmtool.api.routes_dashboard import router as dashboard_router
from pmtool.api.routes_corrections import router as corrections_router
from pmtool.api.routes_ledger import router as ledger_router
from pmtool.api.routes_notifications import router as notifications_router
from pmtool.api.routes_test_runs import router as test_runs_router
from pmtool.api.routes_users import router as users_router
from pmtool.db import make_engine, make_session_factory
from pmtool.models import User
from pmtool.services import feishu_auth, outbox_worker, sessions as sessions_svc
from pmtool.services import password_auth
from pydantic import BaseModel


class LoginIn(BaseModel):
    """账号密码登录请求体。"""

    username: str
    password: str


def _cookie_kwargs(sess) -> dict:
    """会话 Cookie 参数（httponly + samesite=lax + 按过期时间失效）。"""
    return {
        "key": sessions_svc.COOKIE_NAME,
        "value": sess.token,
        "httponly": True,
        "samesite": "lax",
        "path": "/",
        "max_age": int((sess.expires_at - sess.created_at).total_seconds()),
    }

# 飞书后台登记的重定向 URL 必须是绝对地址（docs/09）。
# 可用 FEISHU_REDIRECT_URI 覆盖；未设置时用本服务地址拼出绝对地址。
def _redirect_uri(request: Request) -> str:
    env = os.environ.get("FEISHU_REDIRECT_URI", "").strip()
    if env:
        return env
    base = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if base:
        return f"{base.rstrip('/')}/api/auth/feishu/callback"
    return str(request.base_url).rstrip("/") + "/api/auth/feishu/callback"


# 兼容旧引用（绝对地址改由 _redirect_uri 运行时拼）
REDIRECT_URI = "/api/auth/feishu/callback"


def create_app(session_factory=None, backend: feishu_auth.FeishuAuthBackend | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 定时消费 outbox；测试环境用 OUTBOX_AUTOSTART=0 关掉
        if os.environ.get("OUTBOX_AUTOSTART", "1") == "1":
            outbox_worker.start(app.state.session_factory)
        yield
        outbox_worker.shutdown()

    app = FastAPI(title="pmtool", version="0.1.0", lifespan=lifespan)
    # 命令层的业务错误统一转 400（各路由不必逐个 catch，也不会漏成 500）
    from fastapi.responses import JSONResponse

    from pmtool.services.commands import CommandError

    @app.exception_handler(CommandError)
    async def _command_error_handler(request: Request, exc: CommandError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    # 状态转移非法（含对已作废行操作）统一 409
    from pmtool.state_machines import IllegalTransition

    @app.exception_handler(IllegalTransition)
    async def _illegal_transition_handler(request: Request, exc: IllegalTransition):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if session_factory is None:
        session_factory = make_session_factory(make_engine())
    app.state.session_factory = session_factory
    app.state.feishu_backend = backend or feishu_auth.build_backend()
    # 简单内存态 state 存储（单机 MVP；多实例部署要换 Redis）
    app.state.pending_states = {}

    app.include_router(pm_router)
    app.include_router(dashboard_router)
    app.include_router(ledger_router)
    app.include_router(users_router)
    app.include_router(test_runs_router)
    app.include_router(notifications_router)
    app.include_router(corrections_router)

    # ------------------------------------------------------------------
    # 飞书 OAuth 登录
    # ------------------------------------------------------------------
    @app.get("/api/auth/feishu/login")
    def auth_login(request: Request, as_user: str | None = None):
        """发起登录。

        mock 模式下可用 `?as=<feishu_open_id>` 指定以谁的身份登录
        （否则 mock 会发固定 code，对不上白名单）。
        """
        redirect_uri = _redirect_uri(request)
        url, state = feishu_auth.start_login(
            app.state.feishu_backend, redirect_uri, as_user
        )
        app.state.pending_states[state] = True
        return {"authorize_url": url, "state": state, "redirect_uri": redirect_uri}

    @app.get("/api/auth/feishu/callback")
    def auth_callback(
        request: Request,
        response: Response,
        code: str | None = None,
        state: str | None = None,
        session: Session = Depends(get_session),
    ):
        if not code or not state:
            raise HTTPException(status_code=400, detail="缺少 code 或 state")
        if state not in app.state.pending_states:
            raise HTTPException(status_code=400, detail="state 未知或已使用")
        app.state.pending_states.pop(state, None)
        try:
            user = feishu_auth.complete_login(
                session,
                app.state.feishu_backend,
                code,
                _redirect_uri(request),
                state,
                state,
            )
        except feishu_auth.NotWhitelisted as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        except feishu_auth.LoginError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e

        # 登录成功：签发本系统自己的会话（不持有飞书 token）
        sess = sessions_svc.issue(session, user)
        session.commit()
        cookie_kwargs = _cookie_kwargs(sess)

        # 浏览器流程：授权后是整页跳回本接口，所以直接 302 回前端。
        # Cookie 必须种在「返回的那个响应」上（种在注入的 response 上会被 302 丢掉）。
        if "text/html" in (request.headers.get("accept") or ""):
            from fastapi.responses import RedirectResponse

            target = os.environ.get("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok")
            redirect = RedirectResponse(url=target, status_code=302)
            redirect.set_cookie(**cookie_kwargs)
            return redirect

        response.set_cookie(**cookie_kwargs)

        return {
            "user_id": user.id,
            "name": user.name,
            "role": user.role,
            "token": sess.token,
            "expires_at": sess.expires_at.isoformat(),
        }

    @app.post("/api/auth/logout")
    def auth_logout(
        request: Request, response: Response, session: Session = Depends(get_session)
    ):
        """登出：吊销当前会话（并清 cookie）。"""
        token = None
        auth = request.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        if not token:
            token = request.cookies.get(sessions_svc.COOKIE_NAME)
        revoked = sessions_svc.revoke(session, token) if token else False
        session.commit()
        response.delete_cookie(sessions_svc.COOKIE_NAME, path="/")
        return {"revoked": revoked}

    @app.post("/api/auth/login")
    def auth_login_password(
        body: LoginIn,
        request: Request,
        response: Response,
        session: Session = Depends(get_session),
    ):
        """账号密码登录：签发本系统自己的会话（不持有任何第三方 token）。"""
        try:
            sess = password_auth.login(session, body.username, body.password)
        except password_auth.LoginError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e
        session.commit()
        response.set_cookie(**_cookie_kwargs(sess))
        return {
            "user_id": sess.user_id,
            "token": sess.token,
            "expires_at": sess.expires_at.isoformat(),
        }

    @app.get("/api/auth/mode")
    def auth_mode():
        """登录页要不要显示 mock 的 open_id 输入框（真实飞书模式不需要）。"""
        return {"mock": os.environ.get("FEISHU_MOCK", "1") == "1"}

    @app.get("/api/auth/me")
    def auth_me(request: Request, session: Session = Depends(get_session)):
        """当前登录人（前端用 cookie 拉一次，不再靠 localStorage 里塞 token）。"""
        token = None
        auth = request.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        if not token:
            token = request.cookies.get(sessions_svc.COOKIE_NAME)
        user = sessions_svc.resolve(session, token) if token else None
        if user is None:
            # 本地验证兼容：X-User-Id 头
            uid = request.headers.get("X-User-Id")
            if uid:
                user = session.get(User, uid)
        if user is None:
            raise HTTPException(status_code=401, detail="未登录")
        return {
            "user_id": user.id,
            "name": user.name,
            "role": user.role,
            "via": "session" if token else "header",
        }

    return app


app = create_app() if os.environ.get("PMTOOL_SKIP_APP_BOOTSTRAP") != "1" else None
