"""T6 验收测试：权限矩阵（docs/01-solution-v2.md 1.1）。

矩阵逐格覆盖，每个「—」都要有越权用例被拒。

| 动作 | 研发 | PM | 验收人 | lead |
|---|---|---|---|---|
| 提交验收 | ✔ 仅自己 assignment | ✔ | — | ✔ |
| 判打回 / 判通过 | — | — | ✔ | ✔ |
| 填 / 改责任归属 | — | — | ✔ 首次 | ✔ 纠错 |
| 改 rejected_at / verified_at | — | — | — | ✔ 仅纠错并留痕 |
| 看团队层指标 | — | ✔ | ✔ | ✔ |
| 看个人事实清单 | ✔ 仅自己 | ✔ 所管项目 | ✔ | ✔ |
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import DevAssignment, Project, User  # noqa: E402
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402


@pytest.fixture()
def world(db):
    """四个角色 + 两个项目（一个是别人的项目，用于测「所管项目」范围）。"""
    pm = User(feishu_open_id="ou_pm_t6", name="张敏", role="pm")
    dev = User(feishu_open_id="ou_dev_t6", name="李四", role="dev")
    dev2 = User(feishu_open_id="ou_dev2_t6", name="张三", role="dev")
    qa = User(feishu_open_id="ou_qa_t6", name="王芳", role="qa")
    lead = User(feishu_open_id="ou_lead_t6", name="李总", role="lead")
    outsider_pm = User(feishu_open_id="ou_pm2_t6", name="别人的 PM", role="pm")
    db.add_all([pm, dev, dev2, qa, lead, outsider_pm])
    db.flush()

    my_proj = Project(name="我管的项目", pm_id=pm.id)
    other_proj = Project(name="别人管的项目", pm_id=outsider_pm.id)
    db.add_all([my_proj, other_proj])
    db.flush()

    my_asg = DevAssignment(project_id=my_proj.id, dev_id=dev.id, role="主责")
    other_asg = DevAssignment(project_id=other_proj.id, dev_id=dev.id, role="主责")
    someone_asg = DevAssignment(project_id=my_proj.id, dev_id=dev2.id, role="主责")
    db.add_all([my_asg, other_asg, someone_asg])
    db.flush()

    return {
        "pm": pm, "dev": dev, "dev2": dev2, "qa": qa, "lead": lead,
        "outsider_pm": outsider_pm,
        "my_proj": my_proj, "other_proj": other_proj,
        "my_asg": my_asg, "other_asg": other_asg, "someone_asg": someone_asg,
    }


# ---------------------------------------------------------------------------
# 动作 1：提交验收 —— 研发仅自己 assignment / PM 所管 / lead / 验收人「—」
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,assignment_key,expect", [
    ("dev", "my_asg", True),        # 研发 ✔ 仅自己 assignment
    ("dev", "someone_asg", False),  # 研发 ✗ 别人的 assignment
    ("dev", "other_asg", True),    # 研发 ✔ 仅自己 assignment（不限定项目）
    ("pm", "my_asg", True),         # PM ✔ 所管项目
    ("pm", "other_asg", False),     # PM ✗ 别人管的项目
    ("qa", "my_asg", False),        # 验收人 —
    ("lead", "my_asg", True),       # lead ✔
    ("outsider_pm", "my_asg", False),  # 别人的 PM ✗
])
def test_submit_acceptance_matrix(world, actor_key, assignment_key, expect):
    svc = {
        "dev": perm.can_submit_acceptance,
        "pm": perm.can_submit_acceptance,
        "qa": perm.can_submit_acceptance,
        "lead": perm.can_submit_acceptance,
        "outsider_pm": perm.can_submit_acceptance,
    }
    actor = world[actor_key]
    asg = world[assignment_key]
    proj = world["my_proj"] if asg is world["my_asg"] or asg is world["someone_asg"] else world["other_proj"]
    assert svc[actor_key](actor, asg, proj) is expect


def test_submit_acceptance_qa_denied_via_command(db, world):
    """验收人提交验收 → 服务层直接拒（PermissionDenied）。"""
    with pytest.raises(perm.PermissionDenied):
        cmd.submit_acceptance(
            db, world["qa"], world["my_proj"].id, world["my_asg"].id
        )


# ---------------------------------------------------------------------------
# 动作 2：判打回 / 判通过 —— 只有验收人与 lead
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("pm", False),
    ("qa", True),
    ("lead", True),
    ("outsider_pm", False),
])
def test_verdict_matrix(world, actor_key, expect):
    assert perm.can_verdict(world[actor_key]) is expect


def test_verdict_denied_for_pm_and_dev(db, world):
    """PM 与研发都不能判打回。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    for actor in (world["dev"], world["pm"]):
        with pytest.raises(perm.PermissionDenied):
            cmd.reject_round(
                db, actor, rnd.round_id,
                [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
            )


# ---------------------------------------------------------------------------
# 动作 3：填 / 改责任归属 —— 验收人首次 / lead 纠错 / 其他人 —
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("pm", False),
    ("qa", True),
    ("lead", True),
])
def test_set_responsibility_first_matrix(world, actor_key, expect):
    assert perm.can_set_responsibility_first(world[actor_key]) is expect


@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("pm", False),
    ("qa", False),    # 验收人只能首次，不能纠错
    ("lead", True),
])
def test_correct_responsibility_matrix(world, actor_key, expect):
    assert perm.can_correct_responsibility(world[actor_key]) is expect


def test_correct_follow_up_requires_lead(db, world):
    """纠错只有 lead 能做；qa 也不行。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", responsibility="研发", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    for actor in (world["dev"], world["pm"], world["qa"]):
        with pytest.raises(perm.PermissionDenied):
            cmd.correct_follow_up(
                db, actor, fid, {"responsibility": "需求"}, "想改一下"
            )

    res = cmd.correct_follow_up(
        db, world["lead"], fid, {"responsibility": "需求"}, "裁决：这是需求缺口"
    )
    db.flush()
    assert res.superseded_by


def test_correct_follow_up_requires_reason(db, world):
    """lead 纠错也必须填理由。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    with pytest.raises(cmd.CommandError):
        cmd.correct_follow_up(db, world["lead"], rej.follow_up_ids[0], {"severity": "P1"}, "  ")


# ---------------------------------------------------------------------------
# 动作 4：改 rejected_at / verified_at —— 只有 lead
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("pm", False),
    ("qa", False),
    ("lead", True),
])
def test_correct_timestamps_matrix(world, actor_key, expect):
    assert perm.can_correct_timestamps(world[actor_key]) is expect


def test_correct_timestamps_assert_denied_for_non_lead(world):
    for key in ("dev", "pm", "qa"):
        with pytest.raises(perm.PermissionDenied):
            perm.assert_can_correct_timestamps(world[key])
    perm.assert_can_correct_timestamps(world["lead"])  # 不抛


# ---------------------------------------------------------------------------
# 动作 5：看团队层指标 —— 研发「—」
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("pm", True),
    ("qa", True),
    ("lead", True),
])
def test_team_metrics_matrix(world, actor_key, expect):
    assert perm.can_view_team_metrics(world[actor_key]) is expect


def test_team_metrics_assert_denied_for_dev(world):
    with pytest.raises(perm.PermissionDenied):
        perm.assert_can_view_team_metrics(world["dev"])


# ---------------------------------------------------------------------------
# 动作 6：看个人事实清单 —— 研发仅自己 / PM 所管项目 / 验收人 / lead
# ---------------------------------------------------------------------------
def test_personal_facts_matrix(world):
    dev = world["dev"]
    dev2 = world["dev2"]

    # 研发：仅自己
    assert perm.can_view_personal_facts(world["dev"], dev) is True
    assert perm.can_view_personal_facts(world["dev"], dev2) is False

    # 验收人 / lead：都可以
    assert perm.can_view_personal_facts(world["qa"], dev2) is True
    assert perm.can_view_personal_facts(world["lead"], dev2) is True

    # PM：只能看所管项目里的人
    assert perm.can_view_personal_facts(world["pm"], dev, {world["my_proj"].id}) is True
    assert perm.can_view_personal_facts(world["pm"], dev, None) is False
    assert perm.can_view_personal_facts(world["pm"], dev, set()) is False


def test_personal_facts_assert_denied(world):
    with pytest.raises(perm.PermissionDenied):
        perm.assert_can_view_personal_facts(world["dev"], world["dev2"])
    with pytest.raises(perm.PermissionDenied):
        perm.assert_can_view_personal_facts(world["pm"], world["dev"], None)


# ---------------------------------------------------------------------------
# resolve_follow_up 权限：被指派研发 / 验收人 / lead；PM 与旁人「—」
# ---------------------------------------------------------------------------
def test_resolve_follow_up_permission(db, world):
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    # 旁人（另一个研发）不能提交复验
    with pytest.raises(perm.PermissionDenied):
        cmd.resolve_follow_up(db, world["dev2"], fid)

    # 被指派研发可以
    cmd.resolve_follow_up(db, world["dev"], fid)
    db.flush()


def test_resolve_follow_up_pm_denied(db, world):
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    with pytest.raises(perm.PermissionDenied):
        cmd.resolve_follow_up(db, world["pm"], rej.follow_up_ids[0])


# ---------------------------------------------------------------------------
# 角色列表与矩阵完整性
# ---------------------------------------------------------------------------
def test_roles_tuple_is_fixed(world):
    """角色集合固定为四个，没有未知角色能绕过判定。"""
    assert set(perm.ROLES) == {"dev", "pm", "qa", "lead"}
    ghost = User(feishu_open_id="ou_ghost", name="未知角色", role="ghost")
    assert perm.can_verdict(ghost) is False
    assert perm.can_view_team_metrics(ghost) is False
    assert perm.can_correct_timestamps(ghost) is False
    assert perm.can_set_responsibility_first(ghost) is False
    assert perm.can_correct_responsibility(ghost) is False
    assert perm.can_view_personal_facts(ghost, ghost) is False


# ---------------------------------------------------------------------------
# 纠错不得绕过状态机（审计员发现的漏洞）
# ---------------------------------------------------------------------------
def test_correct_follow_up_rejects_status_and_result(db, world):
    """纠错只允许责任归属 / 时间戳 / severity；status/result 必须走状态机命令。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    for banned in ("status", "result"):
        with pytest.raises(cmd.CommandError) as exc:
            cmd.correct_follow_up(
                db, world["lead"], fid, {banned: "已关闭"}, "想直接关闭"
            )
        assert "状态机" in str(exc.value) or banned in str(exc.value)

    # 原记录状态没被改
    from pmtool.models import FollowUp

    fu = db.get(FollowUp, fid)
    assert fu.status == "待处理"
    assert fu.superseded_by is None


# ---------------------------------------------------------------------------
# 动作 8：业绩时间戳只能由 lead 指定（矩阵 1.1「改 rejected_at / verified_at」）
# ---------------------------------------------------------------------------
def test_non_lead_cannot_specify_resolved_at(db, world):
    """研发提交复验时不能自带 resolved_at（否则可伪造修复时长）。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["my_proj"].id, world["my_asg"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    from datetime import datetime, timezone

    fake = datetime(2020, 1, 1, tzinfo=timezone.utc)
    for actor_key in ("dev", "qa"):
        with pytest.raises(perm.PermissionDenied):
            cmd.resolve_follow_up(db, world[actor_key], fid, resolved_at=fake)

    # 不传时间戳则正常，且时间由服务端自己取（不等于伪造的 2020）
    res = cmd.resolve_follow_up(db, world["dev"], fid)
    db.flush()
    assert res.status == "待确认"
    from pmtool.models import FollowUp

    fu = db.get(FollowUp, fid)
    assert fu.resolved_at is not None
    assert fu.resolved_at.year != 2020


def test_non_lead_cannot_specify_verified_at(db, world):
    """验收人复验时不能自带 verified_at / resolved_at。"""
    from datetime import datetime, timezone

    rnd = cmd.submit_acceptance(db, world["dev"], world["my_proj"].id, world["my_asg"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]
    cmd.resolve_follow_up(db, world["dev"], fid)
    db.flush()

    fake = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(perm.PermissionDenied):
        cmd.verify_follow_up(db, world["qa"], fid, passed=True, verified_at=fake)
    with pytest.raises(perm.PermissionDenied):
        cmd.verify_follow_up(db, world["qa"], fid, passed=True, resolved_at=fake)

    # 不传时间戳正常
    res = cmd.verify_follow_up(db, world["qa"], fid, passed=True)
    db.flush()
    assert res.status == "已关闭"


def test_lead_may_specify_timestamps(db, world):
    """lead 可以指定（权限矩阵里 lead 是 ✔）。"""
    from datetime import datetime, timezone

    rnd = cmd.submit_acceptance(db, world["dev"], world["my_proj"].id, world["my_asg"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]
    when = datetime(2026, 2, 18, tzinfo=timezone.utc)
    res = cmd.resolve_follow_up(db, world["lead"], fid, resolved_at=when)
    db.flush()
    assert res.status == "待确认"
