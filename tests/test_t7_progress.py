"""里程碑命令 + 项目阶段派生测试（T1/T6 补全）。

对应 docs/01-solution-v2.md 3.1：
    轮次状态是权威，项目阶段是派生。
    存在进行中轮次 → 验收中；最近一轮打回 → 返工中；
    全部通过且有里程碑完成 → 已验收；否则 → 研发中。
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import DevAssignment, Milestone, Project, TestRound, User  # noqa: E402
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402
from pmtool.services import progress as progress_svc  # noqa: E402
from pmtool.state_machines import IllegalTransition  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def world(db):
    pm = User(id=_uid(), name="张敏", role="product")
    dev = User(id=_uid(), name="张三", role="dev")
    qa = User(id=_uid(), name="王芳", role="qa")
    lead = User(id=_uid(), name="李总", role="admin")
    outsider_pm = User(id=_uid(), name="别人的PM", role="product")
    db.add_all([pm, dev, qa, lead, outsider_pm])
    db.flush()

    proj = Project(id=_uid(), name="阶段测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(id=_uid(), project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    ms = Milestone(id=_uid(), project_id=proj.id, name="M1")
    db.add(ms)
    db.flush()
    return {
        "pm": pm, "dev": dev, "qa": qa, "lead": lead,
        "outsider_pm": outsider_pm, "project": proj, "assignment": asg,
        "milestone": ms,
    }


# ---------------------------------------------------------------------------
# 项目阶段派生
# ---------------------------------------------------------------------------
def test_stage_is_dev_when_no_rounds(db, world):
    """没有任何轮次 → 研发中。"""
    assert progress_svc.derive_project_stage(db, world["project"].id) == "研发中"


def test_stage_is_accepting_when_pending_round(db, world):
    """存在待验收轮次 → 验收中（轮次是权威）。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    assert progress_svc.derive_project_stage(db, world["project"].id) == "验收中"


def test_stage_is_rework_after_reject(db, world):
    """最近一轮打回 → 返工中。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id
    )
    db.flush()
    cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    assert progress_svc.derive_project_stage(db, world["project"].id) == "返工中"


def test_stage_is_accepted_when_passed_and_milestone_done(db, world):
    """通过 + 有里程碑已完成 → 已验收。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id
    )
    db.flush()
    cmd.pass_round(db, world["qa"], rnd.round_id)
    db.flush()
    # 里程碑未完成时是「验收通过」
    assert progress_svc.derive_project_stage(db, world["project"].id) == "验收通过"

    world["milestone"].status = "已完成"
    db.flush()
    assert progress_svc.derive_project_stage(db, world["project"].id) == "已验收"


def test_stage_is_read_only_no_column(db):
    """阶段是派生只读：projects 表里不能有 status 列（否则会有人手改）。"""
    assert "status" not in Project.__table__.columns


def test_pending_round_wins_over_previous_pass(db, world):
    """有新一轮待验收时优先显示「验收中」（即使前面有过通过）。"""
    r1 = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id
    )
    db.flush()
    cmd.pass_round(db, world["qa"], r1.round_id)
    db.flush()
    # 再开一轮待验收
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    assert progress_svc.derive_project_stage(db, world["project"].id) == "验收中"


# ---------------------------------------------------------------------------
# 里程碑命令
# ---------------------------------------------------------------------------
def test_milestone_transition_happy_path(db, world):
    """未开始 → 进行中 → 已完成，并留审计。"""
    from pmtool.services import audit as audit_svc

    res1 = progress_svc.transition_milestone(
        db, world["pm"], world["milestone"].id, "进行中"
    )
    db.flush()
    assert res1.status == "进行中"
    res2 = progress_svc.transition_milestone(
        db, world["pm"], world["milestone"].id, "已完成"
    )
    db.flush()
    assert res2.status == "已完成"

    logs = audit_svc.trail(db, "milestone", world["milestone"].id)
    assert any(l.field == "status" for l in logs)


def test_milestone_illegal_transition_rejected(db, world):
    """未开始 → 已完成 非法（必须先进行中）；已完成是终态。"""
    with pytest.raises(IllegalTransition):
        progress_svc.transition_milestone(
            db, world["pm"], world["milestone"].id, "已完成"
        )

    progress_svc.transition_milestone(db, world["pm"], world["milestone"].id, "进行中")
    db.flush()
    progress_svc.transition_milestone(db, world["pm"], world["milestone"].id, "已完成")
    db.flush()
    with pytest.raises(IllegalTransition):
        progress_svc.transition_milestone(
            db, world["pm"], world["milestone"].id, "进行中"
        )


def test_milestone_permission_denied_for_dev_and_qa(db, world):
    """研发 / 验收人不能改里程碑（只有 PM 所管项目 / lead）。"""
    for actor in (world["dev"], world["qa"], world["outsider_pm"]):
        with pytest.raises(perm.PermissionDenied):
            progress_svc.transition_milestone(
                db, actor, world["milestone"].id, "进行中"
            )


def test_milestone_lead_can_transition(db, world):
    res = progress_svc.transition_milestone(
        db, world["lead"], world["milestone"].id, "进行中"
    )
    assert res.status == "进行中"


def test_milestone_not_found(db, world):
    with pytest.raises(progress_svc.MilestoneNotFound):
        progress_svc.transition_milestone(
            db, world["pm"], "no-such-milestone", "进行中"
        )


def test_milestone_delay_then_complete(db, world):
    """进行中 → 已延期 → 已完成 是合法路径（状态机声明过）。"""
    progress_svc.transition_milestone(db, world["pm"], world["milestone"].id, "进行中")
    db.flush()
    progress_svc.transition_milestone(db, world["pm"], world["milestone"].id, "已延期")
    db.flush()
    res = progress_svc.transition_milestone(
        db, world["pm"], world["milestone"].id, "已完成"
    )
    assert res.status == "已完成"
