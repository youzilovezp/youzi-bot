"""T43 「研发响应与完成时效」统计（度量页「快速跟进」页签）。

用户口径（2026-12-23 截图「研发响应与完成时效」看板）：
- 任务总数 / 已完成任务数 / 未接受任务数 / 平均接受耗时（小时）/
  平均完成耗时（小时，接受→完成）/ 平均未接受挂起时长（h）；
- 任务状态分布：已完成 / 已接受未完成 / 已完成(未标记接受) / 未接受；
- 各月任务量 + 各月平均接受耗时 + 各月平均完成耗时；
- 各接受人（负责人）平均完成耗时；未接受任务挂起时长（按任务）。

映射（本系统里没有单独的「接受」按钮）：
- 接受 = 第一次「待处理 → 处理中」的状态转移事件（研发点了「开始处理」）；
- 完成 = 已关闭（verified_at 优先，退回 resolved_at）；
- 未接受 = 没关闭且从没被接受过；已完成(未标记接受) = 已关闭但没被接受过。
- 均值没有样本时是 None，不是 0。

2026-12-24：统计对象从卡片改成需求（卡片就是需求，1:1），
所以「建一条待办」= 建一条需求（它自动带上那张卡片），
耗时从**需求的创建时间**起算。
"""

from __future__ import annotations

import os
import sys
import uuid
import json
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.models import FollowUp, FollowUpEvent, Project, Requirement, User  # noqa: E402
from pmtool.services import commands as cmd_svc  # noqa: E402
from pmtool.services import commands_correction as corr_svc  # noqa: E402
from pmtool.services import follow_up_start  # noqa: E402
from pmtool.services import requirements as req_svc  # noqa: E402
from pmtool.services import task_stats as stats_svc  # noqa: E402
from pmtool.services import follow_up_due as due_svc  # noqa: E402
from sqlalchemy import select  # noqa: E402


@pytest.fixture()
def world(db):
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="张三", role="dev")
    dev2 = User(feishu_open_id=f"ou_dev2_{tag}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{tag}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="admin")
    db.add_all([pm, dev, dev2, qa, lead])
    db.flush()
    proj = Project(name="时效统计测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    return {"pm": pm, "dev": dev, "dev2": dev2, "qa": qa, "lead": lead, "project": proj, "db": db}


def _mk_card(world, title, assignee=None):
    """建一条需求（它自动带上那张卡片）—— 统计对象是需求，不是卡片。

    返回 (需求, 卡片)：统计从需求的创建时间起算，卡片的状态跟需求走。
    """
    db = world["db"]
    res = req_svc.create_requirement(
        db,
        world["pm"],
        project_id=world["project"].id,
        title=title,
        assignee_id=(assignee or world["dev"]).id,
    )
    db.flush()
    req = db.get(Requirement, res["id"])
    card = db.execute(
        select(FollowUp).where(
            FollowUp.requirement_id == req.id, FollowUp.superseded_by.is_(None)
        )
    ).scalars().first()
    assert card is not None, "需求必须自带一张卡片"
    return req, card


def _start_at(world, fu, when: datetime):
    """把工单推到处理中，并把「接受」那条状态转移事件的时间改成能算的定值。

    不能用 order_by(at) 找最新那条：同一事务里 now() 是事务开始时间，
    所有事件时间戳一样。按 payload 挑。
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


def test_accept_states_hours_monthly_and_assignee(world):
    db = world["db"]
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    dec1 = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)
    nov5 = datetime(2026, 11, 5, 2, 0, tzinfo=timezone.utc)
    dec2 = datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)

    # A：接受用 1h，接受→关闭 4h（已完成）
    a_req, a = _mk_card(world, "A 已完成")
    a_req.created_at = dec1
    a.created_at = dec1
    db.flush()
    _start_at(world, a, dec1 + timedelta(hours=1))
    cmd_svc.resolve_follow_up(db, world["dev"], a.id)
    cmd_svc.verify_follow_up(
        db, world["lead"], a.id, passed=True, verified_at=dec1 + timedelta(hours=5)
    )

    # B：上月创建，接受用 2h，还挂着（已接受未完成）
    b_req, b = _mk_card(world, "B 已接受未完成")
    b_req.created_at = nov5
    b.created_at = nov5
    db.flush()
    _start_at(world, b, nov5 + timedelta(hours=2))

    # C：创建了 10h 没人接（未接受）
    c_req, c = _mk_card(world, "C 未接受", assignee=world["dev2"])
    c_req.created_at = now - timedelta(hours=10)
    c.created_at = now - timedelta(hours=10)
    db.flush()

    # D：没经过「开始处理」就被关掉（已完成(未标记接受)）
    d_req, d = _mk_card(world, "D 没接受就关了", assignee=world["dev2"])
    d_req.created_at = dec1
    d.created_at = dec1
    d.status = "已关闭"
    d.resolved_at = dec1 + timedelta(hours=3)
    d.verified_at = dec1 + timedelta(hours=3)
    db.flush()

    # E：接受之后被纠错换了一行（事件留在旧行上），接受时间要能沿链找到
    e_req, e = _mk_card(world, "E 纠错过")
    e_req.created_at = dec2
    e.created_at = dec2
    db.flush()
    _start_at(world, e, dec2 + timedelta(hours=4))
    corr_svc.correct_follow_up(
        db, world["lead"], e.id, {"severity": "P1"}, reason="定级错了"
    )

    st = stats_svc.task_stats(db, now=now, project_id=world["project"].id)
    assert st["total"] == 5
    assert st["closed"] == 2, "A 和 D 已关闭"

    by_state = {s["state"]: s["count"] for s in st["accept_states"]}
    assert by_state == {
        "已完成": 1,
        "已接受未完成": 2,
        "已完成(未标记接受)": 1,
        "未接受": 1,
    }
    assert st["unaccepted"] == 1

    # 接受耗时：A=1h, B=2h, E=4h → 平均 2.3h（D 没接受不算，C 未接受不算）
    assert st["avg_accept_hours"] == pytest.approx(2.3)
    # 完成耗时：只有 A（接受→关闭 4h）
    assert st["avg_complete_hours"] == pytest.approx(4.0)
    # 未接受挂起：C 挂了 10h
    assert st["avg_unaccepted_pending_hours"] == pytest.approx(10.0)

    monthly = {m["month"]: m for m in st["monthly"]}
    assert set(monthly) == {"2026-11", "2026-12"}
    assert monthly["2026-11"]["count"] == 1
    assert monthly["2026-11"]["avg_accept_hours"] == pytest.approx(2.0)
    assert monthly["2026-11"]["avg_complete_hours"] is None, "没样本不写 0"
    assert monthly["2026-12"]["count"] == 4
    assert monthly["2026-12"]["avg_accept_hours"] == pytest.approx(2.5)  # (1+4)/2
    assert monthly["2026-12"]["avg_complete_hours"] == pytest.approx(4.0)

    members = {m["user_id"]: m for m in st["by_assignee"]}
    assert members[world["dev"].id]["avg_complete_hours"] == pytest.approx(4.0)
    assert members[world["dev2"].id]["avg_complete_hours"] is None

    assert len(st["unaccepted_tasks"]) == 1
    item = st["unaccepted_tasks"][0]
    assert item["id"] == c_req.id, "未接受清单列的是需求（统计对象是需求）"
    assert item["title"] == "C 未接受"
    assert item["pending_hours"] == pytest.approx(10.0)
    assert item["code"], "要带编号（按任务看挂起时长）"
    assert item["assignee_name"] == "李四"


def test_timing_stats_count_unaccepted_without_due_date(world):
    """没定截止日期的未接需求：不进到期/逾期，但要进未接受挂起。"""
    db = world["db"]
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    req, fu = _mk_card(world, "没定日期的单")
    req.created_at = now - timedelta(hours=3)
    fu.created_at = now - timedelta(hours=3)
    due_svc.set_follow_up_due(db, world["pm"], fu.id, None)
    db.flush()

    st = stats_svc.task_stats(db, now=now, project_id=world["project"].id)
    assert st["no_due"] == 1
    assert st["unaccepted"] == 1
    assert st["avg_unaccepted_pending_hours"] == pytest.approx(3.0)


def test_no_samples_returns_none(world):
    st = stats_svc.task_stats(world["db"], project_id=world["project"].id)
    assert st["total"] == 0
    assert st["avg_accept_hours"] is None
    assert st["avg_complete_hours"] is None
    assert st["avg_unaccepted_pending_hours"] is None
    assert st["monthly"] == []
    assert st["unaccepted_tasks"] == []
    assert st["version"] == "task_stats_v3"
