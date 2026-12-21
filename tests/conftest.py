"""pytest 公共夹具。

测试库用 Alembic 迁移建表（不用 create_all），这样测试也覆盖真实迁移路径，
并且包含迁移里创建的触发器（不可变时间戳）。

库名可用 PMTOOL_TEST_DSN 覆盖（整条 DSN）。
为什么需要覆盖：本机上可能有别的工具同时跑验证（它会建 pmtool_verify_x
之类的库并清自己的 schema）。两个进程共用同一个库时会互相清库，
表现为「单独跑全过、一起跑随机挂」，pytest 通过的结论就不可信了。

库不存在时会自动建：PostgreSQL 不会替 pytest 建库，不建就直接报
「database "..." does not exist」，几百个 error 全是同一个原因。
"""

from __future__ import annotations

import os
import sys

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

from pmtool.dsn import build_dsn  # noqa: E402

# 测试库连接串：PMTOOL_TEST_DSN 覆盖整条；没给就按 PMTOOL_DB_* 分量拼装
# （端口跟着本机实际的 PostgreSQL 走，不要焊死 5433）。
#
# 库名固定是 pmtool_test，不跟 PMTOOL_DB_NAME 走 —— 测试库的用途是固定的，
# 而 PMTOOL_DB_NAME 是「开发库」的名字，两个用途不能混。
TEST_DSN = os.environ.get(
    "PMTOOL_TEST_DSN",
    build_dsn(name="pmtool_test"),
)


def default_test_dsn() -> str:
    """当前生效的测试库连接串。

    测试文件里要自己连库时用这个，不要各写一份字面量 ——
    写了六份，改端口就漏五份。
    """
    return TEST_DSN


def _ensure_database_exists(dsn: str) -> None:
    """测试库不存在就建一个。

    连的是 DSN 里的同一个库（PostgreSQL 不允许在事务里 CREATE DATABASE），
    所以先连到 postgres 维护库再建。库已存在则什么都不做。
    """
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    url = make_url(dsn)
    target = url.database
    if not target:
        return
    # CREATE DATABASE 不能在事务里跑，所以这段连接要开 autocommit
    # （SQLAlchemy 默认自动开事务，那样会报 ActiveSqlTransaction）。
    admin = create_engine(
        url.set(database="postgres"), future=True, isolation_level="AUTOCOMMIT"
    )
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target}
            ).scalar()
            if not exists:
                # 库名来自 DSN（本地配置），不是外部输入；但仍用标识符转义，
                # 免得带连字符之类的问题。
                conn.execute(text(f'CREATE DATABASE "{target}"'))
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def engine():
    """会话级：建库（若缺）+ 清库 + alembic upgrade head。"""
    from pmtool.db import make_engine

    _ensure_database_exists(TEST_DSN)
    e = make_engine(TEST_DSN)
    with e.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    os.environ["DATABASE_URL"] = TEST_DSN
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "alembic"))
    command.upgrade(cfg, "head")

    yield e
    e.dispose()


@pytest.fixture()
def db(engine):
    """每个用例一个事务，结束回滚；不污染后续用例。"""
    from sqlalchemy.orm import Session

    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


# ---------------------------------------------------------------------------
# 测试用的真实会话凭证
# ---------------------------------------------------------------------------
# X-User-Id 旁路已删除，测试不能再靠自报 user id 调接口。
# 这里直接签发真实会话 token（sessions_svc.issue），挂在 user 对象上：
#   u.test_token = issue_session(session, u)   # 必须在最后一次 commit 之后
# 测试里写： headers={"Authorization": f"Bearer {u.test_token}"}
def issue_session(session, user) -> str:
    """签一个真实会话 token（走 sessions 服务，跟登录后拿到的是同一种凭证）。"""
    from pmtool.services import sessions as sessions_svc

    row = sessions_svc.issue(session, user)
    session.commit()
    return row.token


def attach_tokens(session, users) -> None:
    """给一批用户签会话并挂到 user.test_token。

    注意：必须在最后一次 session.commit() **之后**调用，
    SQLAlchemy 默认 expire_on_commit，commit 会清掉对象 __dict__，
    提前挂的动态属性会被丢掉。
    """
    tokens = {u.id: issue_session(session, u) for u in users}
    for u in users:
        u.test_token = tokens[u.id]


def auth_headers(user) -> dict:
    """Authorization 头（真实会话凭证）。"""
    return {"Authorization": f"Bearer {user.test_token}"}
