"""T41 首次部署默认示例数据：空库首次启动自动写入一套能看懂的示例。

用户口径（2026-12-23）：第一次使用的用户打开系统不能全是空表 ——
初始化默认的示例数据：空间 / 项目 / 看板 / 表格 / 需求 / 缺陷 / 看板卡片。

契约：
- 全新库（alembic upgrade head 之后只有四个默认账号）调 seed_sample_data：
  写入 1 个空间（4 个默认账号都是成员）、1 个项目（1:1 看板 + 1:1 表格）、
  2 条需求（各带需求文档 1:1）、3 条缺陷（待处理/处理中/已关闭各一）、
  4 张看板卡片（待处理/处理中/待确认/已关闭四列各一）、2 个里程碑；
- 幂等：已有任何业务数据（空间/项目/需求/工单/缺陷）时再次调用返回 None，
  不新增任何行；
- 缺默认账号（没跑迁移 e7f8a9b0c1d2）时返回 None，不抛异常。
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    Board,
    BoardTable,
    Defect,
    FollowUp,
    Milestone,
    Project,
    Requirement,
    RequirementDoc,
    Space,
    SpaceMember,
    User,
)
from pmtool.services import sample_data  # noqa: E402
from conftest import default_test_dsn  # noqa: E402


@pytest.fixture()
def fresh_deploy_dsn():
    """全新空库 + alembic upgrade head（= 工程第一次部署后的状态）。"""
    base = make_url(default_test_dsn())
    name = f"pmtool_test_sample_{uuid.uuid4().hex[:8]}"
    admin_eng = create_engine(
        base.set(database="postgres"), future=True, isolation_level="AUTOCOMMIT"
    )
    with admin_eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin_eng.dispose()
    dsn = base.set(database=name).render_as_string(hide_password=False)
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = dsn
    try:
        cfg = Config(os.path.join(ROOT, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(ROOT, "alembic"))
        command.upgrade(cfg, "head")
        yield dsn
    finally:
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
        admin_eng = create_engine(
            base.set(database="postgres"), future=True, isolation_level="AUTOCOMMIT"
        )
        with admin_eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_eng.dispose()


def test_seed_sample_data_on_empty_db_covers_all_pages(fresh_deploy_dsn):
    factory = make_session_factory(make_engine(fresh_deploy_dsn))
    s = factory()
    try:
        assert s.query(Project).count() == 0 and s.query(Space).count() == 0, "前置：空库"

        summary = sample_data.seed_sample_data(s)
        assert summary is not None, "空库应当写入示例数据"
        s.commit()

        # 空间：四个默认账号都是成员
        sp = s.query(Space).filter(Space.name == sample_data.SAMPLE_SPACE_NAME).one()
        members = {m.user_id for m in s.query(SpaceMember).filter(SpaceMember.space_id == sp.id)}
        assert len(members) == 4, f"示例空间应有 4 个成员，实际 {len(members)}"

        # 项目：挂在这空间下，有 1:1 看板与 1:1 表格（看板、表格页才有东西看）
        proj = s.query(Project).filter(Project.name == sample_data.SAMPLE_PROJECT_NAME).one()
        assert proj.space_id == sp.id
        pm = s.query(User).filter(User.username == "sunhuaxiu").one()
        assert proj.pm_id == pm.id
        board = s.query(Board).filter(Board.project_id == proj.id).one()
        assert board.table_id is not None, "看板必须配好唯一的表格（1:1）"
        assert s.get(BoardTable, board.table_id) is not None

        # 需求：6 条（2 条带需求文档 + 4 条只为看板上那四种状态）
        reqs = s.query(Requirement).filter(Requirement.project_id == proj.id).all()
        assert len(reqs) == 6
        # 只有前两条带需求文档（1:1）
        with_doc = [r for r in reqs if r.doc_id]
        assert len(with_doc) == 2
        for r in with_doc:
            assert s.get(RequirementDoc, r.doc_id) is not None

        # 缺陷：3 条，覆盖待处理/处理中/已关闭
        defects = s.query(Defect).all()
        assert len(defects) == 3
        assert {d.status for d in defects} == {"待处理", "处理中", "已关闭"}

        # 看板卡片：每条需求自带一张 → 6 张；四列各一
        fus = s.query(FollowUp).all()
        assert len(fus) == 6
        assert {"待处理", "处理中", "待确认", "已关闭"} <= {f.status for f in fus}
        assert all(f.project_id == proj.id for f in fus)
        assert all(f.assignee_id is not None for f in fus)
        assert all(f.code for f in fus)
        assert all(f.requirement_id for f in fus), "每张卡片都该挂在一条需求下"
        assert len({f.requirement_id for f in fus}) == 6, "一条需求最多一张卡片"

        # 里程碑：2 个
        mss = s.query(Milestone).filter(Milestone.project_id == proj.id).all()
        assert len(mss) == 2
        assert {m.status for m in mss} == {"已完成", "未开始"}

        # 幂等：再调一次 —— 已有业务数据，返回 None，且不新增任何行
        assert sample_data.seed_sample_data(s) is None
        s.commit()
        assert s.query(Space).count() == 1
        assert s.query(Project).count() == 1
        assert s.query(FollowUp).count() == 6
    finally:
        s.close()


def test_seed_sample_data_skips_when_business_data_exists(fresh_deploy_dsn):
    """库里已有任何业务数据（如用户自己建过）就不写 —— 不覆盖真实数据。"""
    factory = make_session_factory(make_engine(fresh_deploy_dsn))
    s = factory()
    try:
        admin = s.query(User).filter(User.username == "admin").one()
        s.add(Space(name="用户自己的空间", created_by=admin.id))
        s.commit()

        assert sample_data.seed_sample_data(s) is None
        assert s.query(Project).count() == 0
        assert s.query(Space).count() == 1
    finally:
        s.close()


def test_seed_sample_data_skips_when_default_accounts_missing(fresh_deploy_dsn):
    """默认账号被删掉时不写示例数据，也不抛异常（由调用方决定怎么说）。"""
    factory = make_session_factory(make_engine(fresh_deploy_dsn))
    s = factory()
    try:
        s.execute(text("DELETE FROM users WHERE username = 'xiaoquer'"))
        s.commit()
        assert sample_data.seed_sample_data(s) is None
        assert s.query(Project).count() == 0
    finally:
        s.close()
