"""T42 需求统计（度量页「需求」页签）：处理时长 / 测试打回次数与率 / 打回问题数与均值。

用户口径（2026-12-23）：
- 需要统计研发处理需求的时长，测试打回次数/率，打回问题数/均值；
- 快速跟进（工单）的统计不能和需求统计放在一起 —— 两个要的数据不一样，
  拆成度量页的两个页签：需求（本文件）/ 快速跟进（task_stats）。

契约：
- 需求「已完成」记 completed_at（改回「进行中」清空，重复保存同一状态不重置）；
- 处理时长 = completed_at − created_at（只算已完成的需求）；
- 提交复验次数 = 需求那唯一一张卡片的「状态转移」事件里 to == 待确认 的次数；
- 测试打回次数 = 「复验不通过」事件数；打回率 = 打回次数 ÷ 提交复验次数；
- 打回问题数 = 被打回过的卡片数（同一张卡 / 同一纠错链只算 1 个问题）；
- 均值 = 打回问题数 ÷ 需求总数；没有样本时给 None，不写成 0。

2026-12-24：卡片就是需求（需求 : 卡片 = 1 : 1），
所以「需求下的一张卡」不再是额外造的，而是需求自己带出来的那张。
"""

from __future__ import annotations

import os
import sys
import uuid
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import FollowUp, FollowUpEvent, Project, Requirement, User  # noqa: E402
from pmtool.services import commands as cmd_svc  # noqa: E402
from pmtool.services import commands_correction as corr_svc  # noqa: E402
from pmtool.services import follow_up_create, follow_up_start  # noqa: E402
from pmtool.services import requirement_stats as stats_svc  # noqa: E402
from pmtool.services import requirements as req_svc  # noqa: E402
from pmtool.services.feishu_auth import MockAuthBackend  # noqa: E402
from sqlalchemy import select  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def world(db):
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{tag}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="admin")
    db.add_all([pm, dev, qa, lead])
    db.flush()
    proj = Project(name="需求统计测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    return {
        "pm": pm,
        "dev": dev,
        "qa": qa,
        "lead": lead,
        "project": proj,
        "db": db,
    }


def _mk_req(world, title):
    res = req_svc.create_requirement(
        world["db"],
        world["pm"],
        project_id=world["project"].id,
        title=title,
        assignee_id=world["dev"].id,
    )
    return world["db"].get(Requirement, res["id"])


def _mk_card(world, req):
    """需求自带的那张卡片（需求 : 卡片 = 1 : 1，建需求时就生成了）。"""
    db = world["db"]
    row = db.execute(
        select(FollowUp).where(
            FollowUp.requirement_id == req.id, FollowUp.superseded_by.is_(None)
        )
    ).scalars().first()
    assert row is not None, "需求必须自带一张卡片"
    return row


def _start_at(world, fu, when):
    """把工单推到处理中，并把「接受」那条状态转移事件的时间改成能算的定值。

    注意不能用 order_by(at) 找最新那条：同一个事务里 now() 是事务开始时间，
    所有事件时间戳一样，按时间找不到哪条是「处理中」。按 payload 挑。
    """
    db = world["db"]
    follow_up_start.start_follow_up(db, world["dev"], fu.id)
    events = db.execute(
        select(FollowUpEvent).where(
            FollowUpEvent.follow_up_id == fu.id, FollowUpEvent.type == "状态转移"
        )
    ).scalars().all()
    for ev in events:
        if json.loads(ev.payload or "{}").get("to") == "处理中":
            ev.at = when
    db.flush()


def test_requirement_completed_at_follows_status(world):
    db = world["db"]
    req = _mk_req(world, "完成时间跟着状态走")
    assert req.status == "进行中"
    assert req.completed_at is None

    req_svc.update_requirement(db, world["pm"], req.id, {"status": "已完成"})
    db.refresh(req)
    assert req.status == "已完成"
    first_done = req.completed_at
    assert first_done is not None

    # 重复保存同一个状态不重置完成时间（否则每保存一次处理时长就被洗短）
    req_svc.update_requirement(db, world["pm"], req.id, {"status": "已完成"})
    db.refresh(req)
    assert req.completed_at == first_done

    # 改回进行中清空；再改回已完成重新记
    req_svc.update_requirement(db, world["pm"], req.id, {"status": "进行中"})
    db.refresh(req)
    assert req.completed_at is None
    req_svc.update_requirement(db, world["pm"], req.id, {"status": "已完成"})
    db.refresh(req)
    assert req.completed_at is not None


def test_requirement_stats_hand_computed(world):
    db = world["db"]
    base = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)

    # 需求 A：4 天做完；提交复验 2 次、打回 1 次
    req_a = _mk_req(world, "需求 A")
    req_a.created_at = base
    db.flush()
    card1 = _mk_card(world, req_a)
    card1.created_at = base
    db.flush()
    _start_at(world, card1, base + timedelta(hours=1))
    cmd_svc.resolve_follow_up(db, world["dev"], card1.id)
    cmd_svc.verify_follow_up(db, world["qa"], card1.id, passed=False, reason="再改改")
    cmd_svc.resolve_follow_up(db, world["dev"], card1.id)
    cmd_svc.verify_follow_up(db, world["lead"], card1.id, passed=True)  # lead 可指定时间

    # 需求 A2：提交复验 1 次、没打回（还在「待确认」，没关）
    req_a2 = _mk_req(world, "需求 A2")
    req_a2.created_at = base
    db.flush()
    card2 = _mk_card(world, req_a2)
    card2.created_at = base
    db.flush()
    _start_at(world, card2, base + timedelta(hours=2))
    cmd_svc.resolve_follow_up(db, world["dev"], card2.id)

    req_svc.update_requirement(db, world["pm"], req_a.id, {"status": "已完成"})
    db.refresh(req_a)
    req_a.completed_at = base + timedelta(days=4)
    db.flush()

    # 需求 B：没做完，卡片还没开始处理
    req_b = _mk_req(world, "需求 B")
    _mk_card(world, req_b)

    stats = stats_svc.requirement_stats(db)
    assert stats["total"] == 3
    assert stats["done"] == 1
    assert stats["doing"] == 2
    assert stats["avg_handle_days"] == pytest.approx(4.0)
    assert stats["handle_samples"] == 1

    assert stats["reject_count"] == 1, "需求卡片的「复验不通过」事件共 1 次"
    assert stats["submit_count"] == 3, "需求 A 提交 2 次 + 需求 A2 提交 1 次"
    assert stats["reject_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert stats["rejected_issue_count"] == 1, "只有需求 A 被打回过（同一张只算一个）"
    assert stats["avg_rejected_issues"] == pytest.approx(1 / 3, abs=0.01), (
        "1 个打回问题 ÷ 3 条需求（保留两位小数）"
    )

    rows = {r["id"]: r for r in stats["by_requirement"]}
    assert rows[req_a.id]["handle_days"] == pytest.approx(4.0)
    assert rows[req_a.id]["reject_count"] == 1
    assert rows[req_a.id]["rejected_issue_count"] == 1
    assert rows[req_a.id]["project_name"] == "需求统计测试项目"
    assert rows[req_b.id]["handle_days"] is None, "进行中的需求不算处理时长"
    assert rows[req_b.id]["reject_count"] == 0
    assert rows[req_b.id]["rejected_issue_count"] == 0


def test_reject_through_correction_chain_counts_once(world):
    """纠错换行后：需求归属要继承，打回次数照数，打回问题数还是 1 个。"""
    db = world["db"]
    req = _mk_req(world, "纠错链需求")
    fu = _mk_card(world, req)
    _start_at(world, fu, datetime.now(timezone.utc) - timedelta(hours=2))
    cmd_svc.resolve_follow_up(db, world["dev"], fu.id)
    cmd_svc.verify_follow_up(db, world["qa"], fu.id, passed=False, reason="第一轮打回")

    res = corr_svc.correct_follow_up(
        db, world["lead"], fu.id, {"responsibility": "研发"}, reason="补责任归属"
    )
    new_id = res.follow_up_id
    assert new_id != fu.id
    new_row = db.get(FollowUp, new_id)
    assert new_row.requirement_id == req.id, "纠错生成的新行必须继承需求归属"

    # 新行上再被打回一次：同一个问题，不该算成两个问题
    cmd_svc.resolve_follow_up(db, world["dev"], new_id)
    cmd_svc.verify_follow_up(db, world["qa"], new_id, passed=False, reason="第二轮打回")

    stats = stats_svc.requirement_stats(db, project_id=world["project"].id)
    assert stats["reject_count"] == 2, "两次复验不通过都算打回次数"
    assert stats["rejected_issue_count"] == 1, "同一张工单（跨纠错链）只算一个打回问题"
    assert stats["submit_count"] == 2
    assert stats["reject_rate"] == pytest.approx(1.0)


def test_requirement_stats_api_visible_to_plain_dev(engine):
    """全员可见（和任务统计一样）；接口字段齐全。"""
    factory = make_session_factory(engine)
    session = factory()
    tag = uuid.uuid4().hex[:6]
    dev = User(feishu_open_id=f"ou_t42_{tag}", name="小李", role="dev")
    session.add(dev)
    session.flush()
    session.commit()
    attach_tokens(session, [dev])
    try:
        app = create_app(session_factory=factory, backend=MockAuthBackend())
        client = TestClient(app)
        r = client.get("/api/metrics/requirements", headers=auth_headers(dev))
        assert r.status_code == 200, r.text
        body = r.json()
        for key in (
            "total",
            "done",
            "doing",
            "avg_handle_days",
            "reject_count",
            "submit_count",
            "reject_rate",
            "rejected_issue_count",
            "avg_rejected_issues",
            "by_requirement",
        ):
            assert key in body, f"缺字段 {key}"
        assert body["version"] == "requirement_stats_v1"
    finally:
        session.close()
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM users WHERE feishu_open_id = :a"),
                {"a": dev.feishu_open_id},
            )
