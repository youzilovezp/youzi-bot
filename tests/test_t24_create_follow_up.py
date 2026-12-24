"""T24 新建快速跟进工单：日常 / 线上 / 客户来源的创建命令与接口。

覆盖契约：
- 新工单来源只能是 日常 / 线上 / 客户，前缀对应 TSK / OPS / REQ
- 初始状态待处理，写入初始状态事件与业绩字段审计（不走通用 CRUD）
- 项目 / 负责人必须是真实存在；责任归属留空（不能借日常入口填业绩归属）
- 校验失败返回 400；未知项目 404
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    AuditLog,
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Project,
    User,
)
from pmtool.services import feishu_auth  # noqa: E402
from pmtool.services import follow_up_create as svc  # noqa: E402
from pmtool.services import passwords as pwd  # noqa: E402
from pmtool.services.commands_base import CommandError, NotFound  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


def _world(db):
    lead = User(
        id=_uid(), name="李总", role="admin",
        username=f"t24_{_uid()[:8]}", password_hash=pwd.hash_password("lead123456"),
    )
    dev = User(id=_uid(), name="李四", role="dev", username=f"t24_{_uid()[:8]}")
    db.add_all([lead, dev])
    db.flush()
    proj = Project(id=_uid(), name="新建工单项目", pm_id=lead.id)
    db.add(proj)
    db.flush()
    # 建卡片（= 建需求）要在这个项目里有身份：
    # 项目负责人是 lead，研发是被指派进来的 dev。
    db.add(DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责"))
    db.flush()
    return {"lead": lead, "dev": dev, "project": proj}


def test_create_follow_up_assigns_code_and_audits(db):
    w = _world(db)
    res = svc.create_follow_up(
        db, w["lead"],
        title="  日常发现的问题  ",
        detail="复现步骤",
        source="日常",
        severity="P1",
        project_id=w["project"].id,
        assignee_id=w["dev"].id,
    )
    fu = db.get(FollowUp, res.follow_up_id)
    assert fu.title == "日常发现的问题"
    assert fu.detail == "复现步骤"
    assert fu.source == "日常"
    assert fu.code.startswith("TSK ")
    assert fu.status == "待处理"
    assert fu.priority == "P1"
    assert fu.project_id == w["project"].id
    assert fu.assignee_id == w["dev"].id
    assert fu.responsibility is None

    events = db.execute(
        select(FollowUpEvent).where(FollowUpEvent.follow_up_id == fu.id)
    ).scalars().all()
    assert any(e.type == "状态转移" for e in events)

    audit_fields = {
        a.field
        for a in db.execute(
            select(AuditLog).where(
                AuditLog.entity == "follow_up", AuditLog.entity_id == fu.id
            )
        ).scalars().all()
    }
    assert {"severity", "status"} <= audit_fields


def test_create_follow_up_source_prefixes(db):
    """来源决定卡片前缀（TSK / OPS / REQ）。

    2026-12-24：建卡片会同时建它那条需求（需求 : 卡片 = 1 : 1），
    所以这里要给项目 —— 需求必须挂在项目下。
    """
    w = _world(db)
    online = svc.create_follow_up(
        db, w["lead"], title="线上问题", source="线上", project_id=w["project"].id
    )
    client = svc.create_follow_up(
        db, w["lead"], title="客户问题", source="客户", project_id=w["project"].id
    )
    assert online.code.startswith("OPS ")
    assert client.code.startswith("REQ ")


def test_create_follow_up_defaults_assignee_to_creator(db):
    """不指定负责人时，负责人是创建人自己。

    为什么这条重要：权限规则是「只有这张工单的负责人能开始处理 / 提交复验」。
    之前不指定负责人就把 assignee_id 存成空 —— 于是这张工单**谁都动不了**，
    连创建它的人都点不动，只能改数据库。

    建了就是自己的事，要转手再改负责人（跟所有任务系统一个逻辑）。
    """
    w = _world(db)
    res = svc.create_follow_up(
        db, w["dev"], title="我自己建的问题", project_id=w["project"].id
    )
    fu = db.get(FollowUp, res.follow_up_id)
    assert fu.assignee_id == w["dev"].id, "不指定负责人时应默认指给创建人"

    # 而且这张单要真的能被创建人推进 —— 这正是之前卡住的地方
    from pmtool.services import follow_up_start

    follow_up_start.start_follow_up(db, w["dev"], fu.id)
    db.flush()
    assert fu.status == "处理中"


def test_create_follow_up_explicit_assignee_wins(db):
    """显式指定负责人时，以指定的为准（不被创建人覆盖）。"""
    w = _world(db)
    res = svc.create_follow_up(
        db, w["lead"], title="指给别人", assignee_id=w["dev"].id,
        project_id=w["project"].id,
    )
    fu = db.get(FollowUp, res.follow_up_id)
    assert fu.assignee_id == w["dev"].id


def test_create_follow_up_rejects_bad_input(db):
    w = _world(db)
    with pytest.raises(CommandError):
        svc.create_follow_up(db, w["lead"], title="   ", project_id=w["project"].id)
    with pytest.raises(CommandError):
        svc.create_follow_up(
            db, w["lead"], title="打回来源", source="验收打回", project_id=w["project"].id
        )
    with pytest.raises(CommandError):
        svc.create_follow_up(
            db, w["lead"], title="严重度", severity="P9", project_id=w["project"].id
        )
    with pytest.raises(NotFound):
        svc.create_follow_up(db, w["lead"], title="未知项目", project_id=_uid())
    with pytest.raises(CommandError):
        svc.create_follow_up(
            db, w["lead"], title="未知负责人", assignee_id=_uid(),
            project_id=w["project"].id,
        )
    # 没有项目就没法建（需求必须挂在项目下，卡片是需求的另一种展示）
    with pytest.raises(CommandError):
        svc.create_follow_up(db, w["lead"], title="没项目")


def test_api_create_follow_up(engine):
    factory = make_session_factory(engine)
    session = factory()
    user = User(
        id=_uid(), name="接口新建", username=f"t24api_{_uid()[:8]}",
        password_hash=pwd.hash_password("code123456"), role="dev", active=True,
    )
    proj = Project(id=_uid(), name="接口新建项目")
    session.add_all([user, proj])
    session.flush()
    # 研发被指派进这个项目，才能在里面建卡片（建卡片 = 建需求）
    session.add(DevAssignment(project_id=proj.id, dev_id=user.id, role="主责"))
    session.flush()
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    r = client.post(
        "/api/auth/login",
        json={"username": user.username, "password": "code123456"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    h = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/commands/create-follow-up",
        headers=h,
        json={
            "title": "接口新建日常工单",
            "detail": "补充说明",
            "source": "日常",
            "severity": "P1",
            "project_id": proj.id,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["code"].startswith("TSK ")
    assert body["status"] == "待处理"

    listed = client.get("/api/follow-ups", headers=h)
    assert listed.status_code == 200, listed.text
    mine = next(x for x in listed.json() if x["id"] == body["follow_up_id"])
    assert mine["title"] == "接口新建日常工单"
    assert mine["project_id"] == proj.id

    bad = client.post(
        "/api/commands/create-follow-up",
        headers=h,
        json={"title": "非法来源", "source": "验收打回"},
    )
    assert bad.status_code == 400, bad.text

    session.execute(
        text("DELETE FROM dev_assignments WHERE project_id = :p"), {"p": proj.id}
    )
    session.execute(
        text("DELETE FROM follow_ups WHERE project_id = :p"), {"p": proj.id}
    )
    session.execute(
        text("DELETE FROM requirements WHERE project_id = :p"), {"p": proj.id}
    )
    session.execute(
        text("DELETE FROM projects WHERE id = :p"), {"p": proj.id}
    )
    session.execute(
        text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id}
    )
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()
