"""数据库连接与会话。"""

from __future__ import annotations

import os
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from pmtool.dsn import DEFAULT_DSN, database_url
from pmtool.models import Base

# 本机开发库。原先指向 pmtool_test —— 那个库本机根本不存在（连不上），
# 于是任何没设 DATABASE_URL 的入口（起后端、跑 alembic、seed 脚本）都直接失败。
# pmtool_dev 是本机实际在用的库：README 与 docs 都用它，UI 种子脚本也往它写。
# 测试不走这里：tests/conftest.py 用自己的 PMTOOL_TEST_DSN，且会把
# DATABASE_URL 设成那条 DSN，所以 make_engine() 在测试里连的是测试库。
#
# 连接串不再焊死端口：5433 只是本机基建的映射端口，别人 clone 后用
# PMTOOL_DB_PORT / DATABASE_URL 就能改。拼装规则见 pmtool/dsn.py。


def get_database_url() -> str:
    """当前生效的连接串：DATABASE_URL 优先，否则按 PMTOOL_DB_* 分量拼装。"""
    return database_url()


def make_engine(url: str | None = None):
    # pool_pre_ping：取连接时先探活。回归脚本的 reset_db() 会 DROP DATABASE 重建库
    # （scripts/ui_full_reset.sh 对标准栈只重建库、不重启后端），
    # 连接池里留着的死连接若直接拿去用会抛 OperationalError → HTTP 500；
    # 探活失败时 SQLAlchemy 会丢掉它并换一条新的。
    return create_engine(url or get_database_url(), future=True, pool_pre_ping=True)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def create_all(engine) -> None:
    """测试与本地开发用；生产走 Alembic 迁移。"""
    Base.metadata.create_all(engine)


def drop_all(engine) -> None:
    Base.metadata.drop_all(engine)


@contextmanager
def session_scope(factory) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


__all__ = [
    "DEFAULT_DSN",
    "get_database_url",
    "make_engine",
    "make_session_factory",
    "create_all",
    "drop_all",
    "session_scope",
]
