"""T3 验收测试：三个原子命令 + 全程可追溯 + 业绩字段无通用 update 入口。

覆盖契约：
- submit_acceptance / reject_round / verify_follow_up 三个命令可用
- 一条项目走完「提交验收 → 打回 → 修复 → 复验 → 通过」全程可追溯
- 业绩字段（responsibility / rejected_at / verified_at）无可任意编辑入口
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from sqlalchemy import select

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    NotificationOutbox,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc  # noqa: E402
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402
from pmtool.services.commands_base import CommandError  # noqa: E402
from pmtool.services.permissions import PermissionDenied  # noqa: E402
from pmtool.state_machines import IllegalTransition  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def world(db):
    """一套完整的人与项目：PM 张敏、研发张三、验收人王芳、lead 李总。"""
    pm = User(id=_uid(), name="张敏", role="product")
    dev = User(id=_uid(), name="张三", role="dev")
    qa = User(id=_uid(), name="王芳", role="qa")
    lead = User(id=_uid(), name="李总", role="admin")
    db.add_all([pm, dev, qa, lead])
    db.flush()

    proj = Project(id=_uid(), name="订单系统重构", pm_id=pm.id)
    db.add(proj)
    db.flush()

    asg = DevAssignment(id=_uid(), project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()

    return {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj, "assignment": asg}


# ---------------------------------------------------------------------------
# 命令 1：submit_acceptance
# ---------------------------------------------------------------------------
def test_submit_acceptance_creates_round(db, world):
    res = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id, doc_version="v1.0"
    )
    db.flush()
    assert res.round_no == 1
    rnd = db.get(TestRound, res.round_id)
    assert rnd.result == "待验收"
    assert rnd.doc_version == "v1.0"


def test_submit_acceptance_round_no_increments_per_project(db, world):
    r1 = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    # 先打回才能提交下一轮
    cmd.reject_round(db, world["qa"], r1.round_id, [cmd.IssueInput(title="问题1")])
    db.flush()
    r2 = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    assert r1.round_no == 1 and r2.round_no == 2


def test_submit_acceptance_blocked_by_pending_round(db, world):
    """已有待验收轮次时不能再提交（一轮未结）。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    with pytest.raises(IllegalTransition):
        cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)


def test_submit_acceptance_denied_for_other_dev(db, world):
    """研发不能替别人的 assignment 提交。"""
    other = User(id=_uid(), name="李四", role="dev")
    db.add(other)
    db.flush()
    with pytest.raises(PermissionDenied):
        cmd.submit_acceptance(db, other, world["project"].id, world["assignment"].id)


def test_submit_acceptance_allowed_for_qa_and_product(db, world):
    """2026-12-24 角色改造：测试与产品都能提交验收。"""
    res = cmd.submit_acceptance(
        db, world["qa"], world["project"].id, world["assignment"].id
    )
    assert res.round_id
    db.flush()
    # 清掉这一轮，下一个角色才能再提交（同一项目同时只允许一轮待验收）
    cmd.pass_round(db, world["qa"], res.round_id)
    db.flush()
    res2 = cmd.submit_acceptance(
        db, world["pm"], world["project"].id, world["assignment"].id
    )
    assert res2.round_id


def test_submit_acceptance_queues_no_notification(db, world):
    """提交验收不发通知（2026-12 口径：只在指派时通知被指派人）。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    outs = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().all()
    assert outs == []


def test_submit_acceptance_has_no_precondition_checks(db, world):
    """提交验收不设前置校验（2026-12-24 决定，docs/11 §3.3）。

    为什么要一条测试锁住「什么都没有」：轮次的定义是「一次提交」，不是
    「一轮完整交付」—— 修完一个 bug、做完一个小需求都可以提交一轮。
    将来如果有人加一道门禁（例如「未完成需求 / 未关 P0 缺陷不得提交」），
    现有测试全过，只有这一条会红。
    """
    from datetime import date, timedelta

    from pmtool.models import Defect, Milestone, Requirement

    proj = world["project"]
    # 三个「应该拦住提交」的事实各造一份：未完成需求、未关 P0 缺陷、逾期里程碑
    req = Requirement(id=_uid(), project_id=proj.id, title="尚未完成的需求")
    db.add(req)
    db.flush()
    db.add(
        Defect(
            id=_uid(),
            requirement_id=req.id,
            title="还没修的 P0",
            severity="P0",
            status="待处理",
        )
    )
    db.add(
        Milestone(
            id=_uid(),
            project_id=proj.id,
            name="逾期里程碑",
            planned_at=date.today() - timedelta(days=10),
            status="未开始",
        )
    )
    db.flush()

    # 该挡住的东西都在，这一轮依旧能提交
    res = cmd.submit_acceptance(db, world["dev"], proj.id, world["assignment"].id)
    db.flush()
    assert res.round_no == 1
    assert db.get(TestRound, res.round_id).result == "待验收"

    # 唯一的硬约束仍是「一轮未结不能开新轮」
    with pytest.raises(IllegalTransition):
        cmd.submit_acceptance(db, world["dev"], proj.id, world["assignment"].id)


# ---------------------------------------------------------------------------
# 命令 2：reject_round
# ---------------------------------------------------------------------------
def test_reject_round_creates_rejection_and_n_follow_ups(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(
        db,
        world["qa"],
        rnd.round_id,
        [
            cmd.IssueInput(title="登录按钮错位", severity="P1", responsibility="研发"),
            cmd.IssueInput(title="需求文档缺字段", severity="P2", responsibility="需求"),
        ],
        reason_category="功能缺陷",
        summary="首轮打回",
    )
    db.flush()
    assert len(res.follow_up_ids) == 2

    rej = db.get(Rejection, res.rejection_id)
    assert rej.test_round_id == rnd.round_id
    assert db.get(TestRound, rnd.round_id).result == "打回"

    fus = db.execute(
        select(FollowUp).where(FollowUp.rejection_id == res.rejection_id)
    ).scalars().all()
    assert len(fus) == 2
    # 责任归属在问题级：一轮里各问题责任不同
    assert {f.responsibility for f in fus} == {"研发", "需求"}
    # 引入人 = 本轮被验收的接手记录
    assert all(f.origin_assignment_id == world["assignment"].id for f in fus)


def test_reject_round_defaults_assignee_to_reviewed_dev(db, world):
    """打回的问题没指定负责人时，默认归给本轮被验收的那个研发。

    为什么：打回的意思就是「这版你没做好，改了再交」—— 那个研发正是要动手的人。
    之前不指定就存成空，于是工单**谁都动不了**（权限是「只有负责人能开始处理」），
    验收人打完回单子就躺在那儿没人能推进。
    """
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(
        db, world["qa"], rnd.round_id, [cmd.IssueInput(title="登录按钮错位")]
    )
    db.flush()
    fu = db.get(FollowUp, res.follow_up_ids[0])
    assert fu.assignee_id == world["dev"].id, "默认归给被验收的研发"

    # 并且这张单真的能被那个研发推进
    from pmtool.services import follow_up_start

    follow_up_start.start_follow_up(db, world["dev"], fu.id)
    db.flush()
    assert fu.status == "处理中"


def test_reject_round_explicit_assignee_wins(db, world):
    """显式指定负责人时以指定的为准（不被默认的研发覆盖）。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(
        db,
        world["qa"],
        rnd.round_id,
        [cmd.IssueInput(title="登录按钮错位", assignee_id=world["qa"].id)],
    )
    db.flush()
    fu = db.get(FollowUp, res.follow_up_ids[0])
    assert fu.assignee_id == world["qa"].id


def test_reject_round_one_rejection_per_round(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    cmd.reject_round(db, world["qa"], rnd.round_id, [cmd.IssueInput(title="问题")])
    db.flush()
    with pytest.raises(IllegalTransition):
        cmd.reject_round(db, world["qa"], rnd.round_id, [cmd.IssueInput(title="问题2")])


def test_reject_round_requires_at_least_one_issue(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    with pytest.raises(cmd.CommandError):
        cmd.reject_round(db, world["qa"], rnd.round_id, [])


def test_reject_round_denied_for_dev(db, world):
    """研发不能判打回；测试 / 产品 / 管理员可以。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    with pytest.raises(PermissionDenied):
        cmd.reject_round(db, world["dev"], rnd.round_id, [cmd.IssueInput(title="问题")])


def test_reject_round_validates_responsibility(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    with pytest.raises(cmd.CommandError):
        cmd.reject_round(
            db, world["qa"], rnd.round_id,
            [cmd.IssueInput(title="问题", responsibility="瞎填")],
        )


def test_reject_round_cannot_reject_finalized_round(db, world):
    """终态不可逆：已通过的轮次不能再判打回。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    db.get(TestRound, rnd.round_id).result = "通过"
    db.flush()
    with pytest.raises(IllegalTransition):
        cmd.reject_round(db, world["qa"], rnd.round_id, [cmd.IssueInput(title="问题")])


# ---------------------------------------------------------------------------
# 命令 3：verify_follow_up
# ---------------------------------------------------------------------------
def _make_pending_followup(db, world):
    """造一个「待确认」状态的工单（研发已修完，等验收人复验）。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(db, world["qa"], rnd.round_id, [cmd.IssueInput(title="问题")])
    db.flush()
    fu = db.get(FollowUp, res.follow_up_ids[0])
    fu.assignee_id = world["dev"].id
    db.flush()
    cmd.resolve_follow_up(db, world["dev"], fu.id)
    db.flush()
    return rnd, db.get(FollowUp, fu.id)


def test_verify_passed_closes_follow_up(db, world):
    """判通过 → 已关闭。时间戳由命令自己取当前时间（业绩字段不传参）。"""
    _, fu = _make_pending_followup(db, world)
    res = cmd.verify_follow_up(db, world["qa"], fu.id, passed=True)
    db.flush()
    assert db.get(FollowUp, fu.id).verified_at is not None
    assert res.status == "已关闭"
    assert res.reopened is False
    assert db.get(FollowUp, fu.id).status == "已关闭"


def test_verify_failed_reopens_and_records_event(db, world):
    _, fu = _make_pending_followup(db, world)
    res = cmd.verify_follow_up(
        db, world["qa"], fu.id, passed=False, reason="导出还是缺最后一列"
    )
    db.flush()
    assert res.status == "处理中"
    assert res.reopened is True
    assert db.get(FollowUp, fu.id).status == "处理中"
    # reopen_count 由事件派生
    assert audit_svc.reopen_count(db, fu.id) == 1
    # 打回原因落进「复验不通过」事件：产品要回答「这一轮为什么被打回」
    evs = db.execute(
        select(FollowUpEvent).where(FollowUpEvent.follow_up_id == fu.id)
    ).scalars().all()
    rejected = [e for e in evs if e.type == "复验不通过"]
    assert len(rejected) == 1
    assert "导出还是缺最后一列" in (rejected[0].payload or "")


def test_verify_failed_requires_reason(db, world):
    """打回必须写原因：不写就拦在命令层，状态一点都不动。"""
    _, fu = _make_pending_followup(db, world)
    with pytest.raises(CommandError, match="原因"):
        cmd.verify_follow_up(db, world["qa"], fu.id, passed=False)
    with pytest.raises(CommandError, match="原因"):
        cmd.verify_follow_up(db, world["qa"], fu.id, passed=False, reason="   ")
    db.flush()
    assert db.get(FollowUp, fu.id).status == "待确认", "被拒的打回不能留下半个状态转移"
    assert audit_svc.reopen_count(db, fu.id) == 0


def test_verify_pass_needs_no_reason(db, world):
    """通过不需要原因：只有打回要留痕。"""
    _, fu = _make_pending_followup(db, world)
    res = cmd.verify_follow_up(db, world["qa"], fu.id, passed=True)
    assert res.status == "已关闭"


def test_verify_denied_for_dev(db, world):
    _, fu = _make_pending_followup(db, world)
    with pytest.raises(PermissionDenied):
        cmd.verify_follow_up(db, world["dev"], fu.id, passed=True)


def test_verify_requires_pending_confirm_status(db, world):
    _, fu = _make_pending_followup(db, world)
    db.get(FollowUp, fu.id).status = "处理中"
    db.flush()
    with pytest.raises(IllegalTransition):
        cmd.verify_follow_up(db, world["qa"], fu.id, passed=True)


# ---------------------------------------------------------------------------
# 端到端：提交验收 → 打回 → 修复 → 复验 → 通过
# ---------------------------------------------------------------------------
def test_full_flow_traceable(db, world):
    """整条链路走通，且每一步都有审计/事件可追。"""
    # ① 提交验收
    r1 = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id, doc_version="v1"
    )
    db.flush()

    # ② 判打回（两条问题：一条研发、一条需求），研发责任的问题指派给张三
    rej = cmd.reject_round(
        db, world["qa"], r1.round_id,
        [
            cmd.IssueInput(
                title="登录按钮错位", severity="P1", responsibility="研发",
                assignee_id=world["dev"].id,
            ),
            cmd.IssueInput(title="需求缺字段", severity="P2", responsibility="需求"),
        ],
    )
    db.flush()

    # ③ 研发修复 → 待确认（必须经命令；直接改字段会绕过审计）
    dev_issue = db.get(FollowUp, rej.follow_up_ids[0])
    cmd.resolve_follow_up(db, world["dev"], dev_issue.id)
    db.flush()

    # ④ 复验不通过 → 打回处理中
    v1 = cmd.verify_follow_up(
        db, world["qa"], dev_issue.id, passed=False, reason="复验没过"
    )
    db.flush()
    assert v1.reopened is True

    # ⑤ 再修 → 待确认 → 通过
    cmd.resolve_follow_up(db, world["dev"], dev_issue.id)
    db.flush()
    v2 = cmd.verify_follow_up(db, world["qa"], dev_issue.id, passed=True)
    db.flush()
    assert v2.status == "已关闭"
    assert audit_svc.reopen_count(db, dev_issue.id) == 1

    # ⑥ 提交第 2 轮 → 通过
    r2 = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    assert r2.round_no == 2
    db.get(TestRound, r2.round_id).result = "通过"
    db.flush()

    # 全程可追溯：审计里有状态转移、打回、复验；事件里有复验不通过
    round_logs = audit_svc.trail(db, "test_round", r1.round_id)
    assert any(entry.field == "result" and entry.new_value == "打回" for entry in round_logs)
    fu_logs = audit_svc.trail(db, "follow_up", dev_issue.id)
    assert len(fu_logs) >= 4  # 待处理→处理中→待确认→处理中→待确认→已关闭
    events = db.execute(
        select(FollowUpEvent).where(FollowUpEvent.follow_up_id == dev_issue.id)
    ).scalars().all()
    assert any(e.type == "复验不通过" for e in events)


# ---------------------------------------------------------------------------
# 业绩字段：没有通用 update 入口
# ---------------------------------------------------------------------------
def test_no_generic_update_command_for_performance_fields(db, world):
    """命令模块不暴露通用 update；业绩字段只能经三个命令或纠错写入。"""
    public = [n for n in dir(cmd) if not n.startswith("_")]
    for forbidden in ("update_follow_up", "patch_follow_up", "set_responsibility",
                      "update_test_round", "generic_update"):
        assert forbidden not in public, f"不应存在通用更新入口: {forbidden}"


def test_responsibility_only_written_by_command(db, world):
    """新建的 follow_up 责任归属来自问题级输入，不是先建后改。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", responsibility="环境")],
    )
    db.flush()
    fu = db.get(FollowUp, res.follow_up_ids[0])
    assert fu.responsibility == "环境"


# ---------------------------------------------------------------------------
# pass_round：判通过（待验收 → 通过）
# ---------------------------------------------------------------------------
def test_pass_round_moves_to_pass(db, world):
    """判通过：待验收 → 通过，并留审计。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.pass_round(db, world["qa"], rnd.round_id)
    db.flush()
    assert res.result == "通过"
    logs = audit_svc.trail(db, "test_round", rnd.round_id)
    assert any(entry.field == "result" and entry.new_value == "通过" for entry in logs)


def test_pass_round_denied_for_dev(db, world):
    """研发不能判通过；测试 / 产品 / 管理员可以。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    with pytest.raises(perm.PermissionDenied):
        cmd.pass_round(db, world["dev"], rnd.round_id)


def test_pass_round_rejects_already_rejected(db, world):
    """已打回的轮次不能再判通过（终态不可逆）。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    with pytest.raises(IllegalTransition):
        cmd.pass_round(db, world["qa"], rnd.round_id)


# ---------------------------------------------------------------------------
# 审计覆盖业绩字段（走命令真实路径，不是直接调 audit helper）
# ---------------------------------------------------------------------------
def test_reject_round_audits_performance_fields(db, world):
    """reject_round 必须把 responsibility / origin_assignment_id / severity 写进 audit_log。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", severity="P0", responsibility="研发",
                        assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    logs = audit_svc.trail(db, "follow_up", fid)
    fields = {entry.field for entry in logs}
    assert "responsibility" in fields, fields
    assert "origin_assignment_id" in fields, fields
    assert "severity" in fields, fields
    assert "status" in fields, fields


def test_resolve_follow_up_audits_resolved_at(db, world):
    """resolve_follow_up 写 resolved_at 时必须落审计。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]
    # 业绩时间戳不能由 dev 指定（矩阵 1.1）；命令自己取当前时间，仍必须落审计
    cmd.resolve_follow_up(db, world["dev"], fid)
    db.flush()

    logs = audit_svc.trail(db, "follow_up", fid)
    assert any(entry.field == "resolved_at" and entry.new_value for entry in logs), \
        [entry.field for entry in logs]


def test_verify_follow_up_audits_verified_at(db, world):
    """verify_follow_up 写 verified_at 时必须落审计。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]
    cmd.resolve_follow_up(db, world["dev"], fid)
    db.flush()
    # 同上：qa 不得指定 verified_at
    cmd.verify_follow_up(db, world["qa"], fid, passed=True)
    db.flush()

    logs = audit_svc.trail(db, "follow_up", fid)
    assert any(entry.field == "verified_at" and entry.new_value for entry in logs), \
        [entry.field for entry in logs]


def test_correct_follow_up_audits_every_corrected_field(db, world):
    """lead 纠错：每个被纠字段都要有审计，且带理由。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", responsibility="研发", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]
    cmd.correct_follow_up(db, world["lead"], fid, {"responsibility": "需求"}, "裁决：需求缺口")
    db.flush()

    logs = audit_svc.trail(db, "follow_up", fid)
    # 字段级审计写在新行（superseded_by 指向的那条）上
    from pmtool.models import FollowUp as FollowUpModel

    orig = db.get(FollowUpModel, fid)
    new_logs = audit_svc.trail(db, "follow_up", orig.superseded_by)
    got = [entry for entry in new_logs if entry.field == "responsibility"]
    assert got, [entry.field for entry in new_logs]
    assert any("需求" in (entry.new_value or "") for entry in got)
    assert any("裁决：需求缺口" in (entry.new_value or "") for entry in got)
    # 原行上只记也有一条 superseded_by 审计
    assert any(entry.field == "superseded_by" for entry in logs)
