"""应用装配：FastAPI app + 登录路由（飞书 OAuth）+ outbox 定时消费。"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session, router as pm_router
from pmtool.api.routes_dashboard import router as dashboard_router
from pmtool.db import make_engine, make_session_factory
from pmtool.services import feishu_auth, outbox_worker, sessions as sessions_svc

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

    # ------------------------------------------------------------------
    # 飞书 OAuth 登录
    # ------------------------------------------------------------------
    @app.get("/api/auth/feishu/login")
    def auth_login(request: Request):
        url, state = feishu_auth.start_login(
            app.state.feishu_backend, REDIRECT_URI
        )
        app.state.pending_states[state] = True
        return {"authorize_url": url, "state": state}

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
                session, app.state.feishu_backend, code, REDIRECT_URI, state, state
            )
        except feishu_auth.NotWhitelisted as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        except feishu_auth.LoginError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e

        # 登录成功：签发本系统自己的会话（不持有飞书 token）
        sess = sessions_svc.issue(session, user)
        session.commit()
        response.set_cookie(
            sessions_svc.COOKIE_NAME,
            sess.token,
            httponly=True,
            samesite="lax",
            path="/",
        )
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

    return app


app = create_app() if os.environ.get("PMTOOL_SKIP_APP_BOOTSTRAP") != "1" else None
