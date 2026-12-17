"""数据库连接与会话。"""

from __future__ import annotations

import os
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from pmtool.models import Base

DEFAULT_DSN = "postgresql+psycopg://postgres:postgres@127.0.0.1:55432/pmtool_test"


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
