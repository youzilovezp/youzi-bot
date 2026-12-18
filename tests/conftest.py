"""pytest 公共夹具。

测试库用 Alembic 迁移建表（不用 create_all），这样测试也覆盖真实迁移路径，
并且包含迁移里创建的触发器（不可变时间戳）。

库名可用 PMTOOL_TEST_DSN 覆盖（整条 DSN）。
为什么需要覆盖：本机上可能有别的工具同时跑验证（它会建 pmtool_verify_x
之类的库并清自己的 schema）。两个进程共用 pmtool_test 时会互相清库，
表现为「单独跑全过、一起跑随机挂」——pytest 通过的结论就不可信了。
"""

from __future__ import annotations

import os
import sys

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

TEST_DSN = os.environ.get(
    "PMTOOL_TEST_DSN",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test",
)


@pytest.fixture(scope="session")
def engine():
    """会话级：清库 + alembic upgrade head。"""
    from pmtool.db import make_engine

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
