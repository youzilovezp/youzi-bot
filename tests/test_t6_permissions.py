"""T6 验收测试：权限矩阵（docs/01-solution-v2.md 1.1，2026-12-24 角色改造后）。

矩阵逐格覆盖，每个「—」都要有越权用例被拒。

角色已经改成四个（没有「负责人/PM」这个角色）：

| 动作 | 研发 | 测试 | 产品 | 管理员 |
|---|---|---|---|---|
| 提交验收 | ✔ 仅自己 assignment | ✔ | ✔ | ✔ |
| 判打回 / 判通过 | — | ✔ | ✔ | ✔ |
| 填 / 改责任归属 | — | ✔ 首次 | ✔ 首次 | ✔ 纠错 |
| 改 rejected_at / verified_at | — | — | — | ✔ 仅纠错并留痕 |
| 看团队层指标 | — | — | ✔ | ✔ |
| 看个人事实清单 | ✔ 仅自己 | ✔ | ✔ | ✔ |
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import DevAssignment, Project, ProjectMember, User  # noqa: E402
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402


@pytest.fixture()
def world(db):
    """四个角色 + 一个「外人」+ 两个项目（用于测项目范围）。"""
    product = User(feishu_open_id="ou_product_t6", name="张敏", role="product")
    dev = User(feishu_open_id="ou_dev_t6", name="李四", role="dev")
    dev2 = User(feishu_open_id="ou_dev2_t6", name="张三", role="dev")
    qa = User(feishu_open_id="ou_qa_t6", name="王芳", role="qa")
    admin = User(feishu_open_id="ou_admin_t6", name="李总", role="admin")
    outsider = User(feishu_open_id="ou_product2_t6", name="别的人", role="product")
    db.add_all([product, dev, dev2, qa, admin, outsider])
    db.flush()

    my_proj = Project(name="我管的项目", pm_id=product.id)
    other_proj = Project(name="别人管的项目", pm_id=outsider.id)
    db.add_all([my_proj, other_proj])
    db.flush()

    my_asg = DevAssignment(project_id=my_proj.id, dev_id=dev.id, role="主责")
    other_asg = DevAssignment(project_id=other_proj.id, dev_id=dev.id, role="主责")
    someone_asg = DevAssignment(project_id=my_proj.id, dev_id=dev2.id, role="主责")
    db.add_all([my_asg, other_asg, someone_asg])
    db.flush()

    return {
        "db": db,
        "product": product, "dev": dev, "dev2": dev2, "qa": qa, "admin": admin,
        "outsider": outsider,
        "my_proj": my_proj, "other_proj": other_proj,
        "my_asg": my_asg, "other_asg": other_asg, "someone_asg": someone_asg,
    }


def db_session(world):
    """world fixture 里的 db session（权限判定现在要查项目成员表）。"""
    return world["db"]


# ---------------------------------------------------------------------------
# 动作 1：提交验收：研发仅自己 assignment / 测试 / 产品 / 管理员
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,assignment_key,expect", [
    ("dev", "my_asg", True),        # 研发 ✔ 仅自己 assignment
    ("dev", "someone_asg", False),  # 研发 ✗ 别人的 assignment
    ("dev", "other_asg", True),     # 研发 ✔ 自己 assignment（不限定项目）
    ("qa", "my_asg", True),         # 测试 ✔
    ("qa", "other_asg", True),      # 测试 ✔
    ("product", "my_asg", True),    # 产品 ✔
    ("product", "other_asg", True),  # 产品 ✔
    ("admin", "my_asg", True),      # 管理员 ✔
    ("outsider", "my_asg", True),   # 另一个产品也 ✔（角色能力与项目无关）
])
def test_submit_acceptance_matrix(world, actor_key, assignment_key, expect):
    asg = world[assignment_key]
    proj = (
        world["my_proj"]
        if asg is world["my_asg"] or asg is world["someone_asg"]
        else world["other_proj"]
    )
    assert perm.can_submit_acceptance(db_session(world), world[actor_key], asg, proj) is expect


def test_submit_acceptance_dev_denied_via_command(db, world):
    """研发替别人的 assignment 提交验收 → 服务层直接拒。"""
    with pytest.raises(perm.PermissionDenied):
        cmd.submit_acceptance(
            db, world["dev"], world["my_proj"].id, world["someone_asg"].id
        )


# ---------------------------------------------------------------------------
# 动作 2：判打回 / 判通过：测试 / 产品 / 管理员（研发「—」）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", True),
    ("product", True),
    ("admin", True),
    ("outsider", True),
])
def test_verdict_matrix(world, actor_key, expect):
    assert perm.can_verdict(db_session(world), world[actor_key]) is expect


def test_verdict_denied_for_dev(db, world):
    """研发不能判打回。"""
    rnd = cmd.submit_acceptance(
        db, world["dev"], world["my_proj"].id, world["my_asg"].id
    )
    db.flush()
    with pytest.raises(perm.PermissionDenied):
        cmd.reject_round(
            db, world["dev"], rnd.round_id,
            [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
        )


# ---------------------------------------------------------------------------
# 动作 3：填 / 改责任归属：测试/产品首次 / 管理员纠错 / 研发「—」
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", True),
    ("product", True),
    ("admin", True),
])
def test_set_responsibility_first_matrix(world, actor_key, expect):
    assert perm.can_set_responsibility_first(db_session(world), world[actor_key]) is expect


@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", False),      # 测试 / 产品只能首次，不能纠错
    ("product", False),
    ("admin", True),
])
def test_correct_responsibility_matrix(world, actor_key, expect):
    assert perm.can_correct_responsibility(world[actor_key]) is expect


def test_correct_follow_up_requires_admin(db, world):
    """纠错只有管理员能做；测试 / 产品 / 研发都不行。"""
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

    for actor in (world["dev"], world["qa"], world["product"]):
        with pytest.raises(perm.PermissionDenied):
            cmd.correct_follow_up(
                db, actor, fid, {"responsibility": "需求"}, "想改一下"
            )

    res = cmd.correct_follow_up(
        db, world["admin"], fid, {"responsibility": "需求"}, "裁决：这是需求缺口"
    )
    db.flush()
    assert res.superseded_by


def test_correct_follow_up_requires_reason(db, world):
    """管理员纠错也必须填理由。"""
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
        cmd.correct_follow_up(db, world["admin"], rej.follow_up_ids[0], {"severity": "P1"}, "  ")


# ---------------------------------------------------------------------------
# 动作 4：改 rejected_at / verified_at：只有管理员
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", False),
    ("product", False),
    ("admin", True),
])
def test_correct_timestamps_matrix(world, actor_key, expect):
    assert perm.can_correct_timestamps(world[actor_key]) is expect


def test_correct_timestamps_assert_denied_for_non_admin(world):
    for key in ("dev", "qa", "product"):
        with pytest.raises(perm.PermissionDenied):
            perm.assert_can_correct_timestamps(world[key])
    perm.assert_can_correct_timestamps(world["admin"])  # 不抛


# ---------------------------------------------------------------------------
# 动作 5：看团队层指标：只有产品与管理员
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", False),
    ("product", True),
    ("admin", True),
])
def test_team_metrics_matrix(world, actor_key, expect):
    assert perm.can_view_team_metrics(world[actor_key]) is expect


def test_team_metrics_assert_denied_for_dev_and_qa(world):
    for key in ("dev", "qa"):
        with pytest.raises(perm.PermissionDenied):
            perm.assert_can_view_team_metrics(world[key])


# ---------------------------------------------------------------------------
# 动作 6：看空间：产品只读可见，管理员能管；研发与测试看不到
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("actor_key,expect", [
    ("dev", False),
    ("qa", False),
    ("product", True),
    ("admin", True),
])
def test_can_view_spaces_matrix(world, actor_key, expect):
    assert perm.can_view_spaces(world[actor_key]) is expect


# ---------------------------------------------------------------------------
# 动作 7：看个人事实清单：研发仅自己 / 测试 / 产品 / 管理员
# ---------------------------------------------------------------------------
def test_personal_facts_matrix(world):
    dev = world["dev"]
    dev2 = world["dev2"]

    # 研发：仅自己
    assert perm.can_view_personal_facts(world["dev"], dev) is True
    assert perm.can_view_personal_facts(world["dev"], dev2) is False

    # 测试 / 管理员：都可以看任何人
    assert perm.can_view_personal_facts(world["qa"], dev2) is True
    assert perm.can_view_personal_facts(world["admin"], dev2) is True

    # 产品：只能看「所管项目」里的人（范围过滤是审计要求，不能顺手放开）
    assert perm.can_view_personal_facts(world["product"], dev2, {world["my_proj"].id}) is True
    assert perm.can_view_personal_facts(world["product"], dev2, None) is False
    assert perm.can_view_personal_facts(world["product"], dev2, set()) is False


def test_personal_facts_assert_denied(world):
    with pytest.raises(perm.PermissionDenied):
        perm.assert_can_view_personal_facts(world["dev"], world["dev2"])


# ---------------------------------------------------------------------------
# resolve_follow_up 权限：被指派研发 / 测试 / 产品 / 管理员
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


def test_resolve_follow_up_test_allowed_product_denied(db, world):
    """测试能提交复验；产品不能（原来 pm 就不在这张表里，不顺手扩权）。"""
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

    with pytest.raises(perm.PermissionDenied):
        cmd.resolve_follow_up(db, world["product"], fid)

    # 测试可以
    res = cmd.resolve_follow_up(db, world["qa"], fid)
    db.flush()
    assert res.status == "待确认"


# ---------------------------------------------------------------------------
# 权限随项目走：项目级角色决定项目内可做什么
# ---------------------------------------------------------------------------
def test_project_role_overrides_global_role_for_verdict(db, world):
    """全局研发，但本项目里被标成测试 → 能判通过。

    这是「权限随项目走」的核心：同一个人在 A 项目是研发（不能判），
    在 B 项目是测试（能判）。只看全局角色的话做不到这件事。
    """
    proj = world["my_proj"]
    db.add(ProjectMember(project_id=proj.id, user_id=world["dev"].id, role="qa"))
    db.flush()

    # 项目级角色（qa）→ 能判
    assert perm.can_verdict(db, world["dev"], proj.id) is True
    # 不给项目上下文 → 回落全局角色（研发）→ 不能判
    assert perm.can_verdict(db, world["dev"]) is False


def test_project_role_dev_cannot_verdict_even_if_global_qa(db, world):
    """全局测试，但本项目里被标成研发 → 不能判结论。

    为什么是「覆盖」而不是「取并集」：管理员把某人设成项目内研发，
    意思就是「这个项目里他归研发管」。取并集的话全局测试身份会永远赢，
    这个设置就完全无效 —— 那不如不设。
    """
    proj = world["my_proj"]
    db.add(ProjectMember(project_id=proj.id, user_id=world["qa"].id, role="dev"))
    db.flush()

    assert perm.can_verdict(db, world["qa"], proj.id) is False
    # 别的项目里没有项目级身份 → 仍能用全局角色
    assert perm.can_verdict(db, world["qa"], world["other_proj"].id) is True


def test_project_role_is_not_member_falls_back_to_global(db, world):
    """不是本项目成员 → 回落全局角色。"""
    proj = world["my_proj"]
    # qa 不是 my_proj 的成员，但全局角色是 qa → 能判
    assert perm.can_verdict(db, world["qa"], proj.id) is True


def test_project_role_admin_flag_still_wins(db, world):
    """管理员标记**不**给流程能力（与 can_verdict 同一原则）。

    管理员标记给的是「管人、管空间、纠错」，不是流程里的位置。
    被设为管理员的研发在项目里仍然不能判结论 ——
    否则「角色」和「管理员」就混成一件事，流程责任说不清。
    """
    proj = world["my_proj"]
    db.add(ProjectMember(project_id=proj.id, user_id=world["dev"].id, role="dev"))
    db.flush()
    world["dev"].is_admin = True
    db.flush()
    # 项目级角色是 dev → 不能判
    assert perm.can_verdict(db, world["dev"], proj.id) is False
    # 不给项目上下文 → 仍是全局角色 dev → 不能判
    assert perm.can_verdict(db, world["dev"]) is False
    # 但纠错能力（管理员性质）在：可以改业绩时间戳
    assert perm.can_correct_timestamps(world["dev"]) is True


def test_project_role_submit_acceptance(db, world):
    """项目级角色也管提交验收。"""
    proj = world["my_proj"]
    asg = world["someone_asg"]  # dev2 的接手记录

    # dev2 全局是研发，在本项目里被标成测试 → 能替别人的 assignment 提交
    db.add(ProjectMember(project_id=proj.id, user_id=world["dev2"].id, role="qa"))
    db.flush()
    assert perm.can_submit_acceptance(db, world["dev2"], asg, proj) is True

    # 反过来：qa 全局是测试，但本项目里是研发 → 只能提交自己的
    db.add(ProjectMember(project_id=proj.id, user_id=world["qa"].id, role="dev"))
    db.flush()
    assert perm.can_submit_acceptance(db, world["qa"], world["my_asg"], proj) is False


def test_project_role_verdict_through_command(db, world):
    """走命令也要认项目级角色：项目内研发判打回 → 403。"""
    proj = world["my_proj"]
    db.add(ProjectMember(project_id=proj.id, user_id=world["qa"].id, role="dev"))
    db.flush()

    rnd = cmd.submit_acceptance(
        db, world["dev"], proj.id, world["my_asg"].id
    )
    db.flush()
    with pytest.raises(perm.PermissionDenied):
        cmd.reject_round(
            db, world["qa"], rnd.round_id,
            [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
        )


# ---------------------------------------------------------------------------
# 角色列表与矩阵完整性
# ---------------------------------------------------------------------------
def test_roles_tuple_is_fixed(world):
    """角色集合固定为四个，没有未知角色能绕过判定。"""
    assert set(perm.ROLES) == {"dev", "qa", "product", "admin"}
    ghost = User(feishu_open_id="ou_ghost", name="未知角色", role="ghost")
    assert perm.can_verdict(db_session(world), ghost) is False
    assert perm.can_view_team_metrics(ghost) is False
    assert perm.can_correct_timestamps(ghost) is False
    assert perm.can_set_responsibility_first(db_session(world), ghost) is False
    assert perm.can_correct_responsibility(ghost) is False
    assert perm.can_view_personal_facts(ghost, ghost) is False
    assert perm.can_view_spaces(ghost) is False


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
                db, world["admin"], fid, {banned: "已关闭"}, "想直接关闭"
            )
        assert "状态机" in str(exc.value) or banned in str(exc.value)

    # 原记录状态没被改
    from pmtool.models import FollowUp

    fu = db.get(FollowUp, fid)
    assert fu.status == "待处理"
    assert fu.superseded_by is None


# ---------------------------------------------------------------------------
# 动作 8：业绩时间戳只能由管理员指定（矩阵 1.1「改 rejected_at / verified_at」）
# ---------------------------------------------------------------------------
def test_non_admin_cannot_specify_resolved_at(db, world):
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
    for actor_key in ("dev", "qa", "product"):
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


def test_non_admin_cannot_specify_verified_at(db, world):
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


def test_admin_may_specify_timestamps(db, world):
    """管理员可以指定（权限矩阵里管理员是 ✔）。"""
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
    res = cmd.resolve_follow_up(db, world["admin"], fid, resolved_at=when)
    db.flush()
    assert res.status == "待确认"
