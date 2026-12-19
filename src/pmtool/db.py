"""数据库连接与会话。"""

from __future__ import annotations

import os
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from pmtool.models import Base

# 本机开发库。原先指向 pmtool_test —— 那个库本机根本不存在（连不上），
# 于是任何没设 DATABASE_URL 的入口（起后端、跑 alembic、seed 脚本）都直接失败。
# pmtool_dev 是本机实际在用的库：README 与 docs 都用它，UI 种子脚本也往它写。
# 测试不走这里：tests/conftest.py 用自己的 PMTOOL_TEST_DSN，且会把
# DATABASE_URL 设成那条 DSN，所以 make_engine() 在测试里连的是测试库。
DEFAULT_DSN = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_dev"


def get_database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


def make_engine(url: str | None = None):
    return create_engine(url or get_database_url(), future=True)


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
