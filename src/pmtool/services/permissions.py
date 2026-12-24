"""权限判定：角色 × 动作 × 数据范围矩阵。

对应 docs/01-solution-v2.md 1.1 的表格。

| 动作 | 研发 | PM | 验收人 | lead |
|---|---|---|---|---|
| 提交验收（新建 test_round） | ✔ 仅自己 assignment | ✔ | — | ✔ |
| 判打回 / 判通过 | — | — | ✔ | ✔ |
| 填 / 改责任归属 | — | — | ✔ 首次 | ✔ 纠错 |
| 改 rejected_at / verified_at | — | — | — | ✔ 仅纠错并留痕 |
| 看团队层指标 | — | ✔ | ✔ | ✔ |
| 看个人事实清单 | ✔ 仅自己 | ✔ 所管项目 | ✔ | ✔ |

设计要点：这是「谁能做什么」的业务规则，**不放在状态机里**（状态机只管转移合法性）。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, Project, SpaceMember, User


class PermissionDenied(Exception):
    """越权。API 层转成 403。"""


ROLES = ("dev", "pm", "qa", "lead")

# 角色代码 → 界面上说给人听的说法。
# 错误提示里直接写「仅 lead 可纠错」对不熟悉内部角色代码的人零信息量：
# lead 在界面上叫「管理员」，pm 叫「PM」，qa 叫「验收」。
ROLE_NAMES: dict[str, str] = {
    "dev": "研发",
    "pm": "PM",
    "qa": "验收",
    "lead": "管理员",
}


def role_name(role: str) -> str:
    """角色代码 → 人话；未知角色回退到原值（不猜）。"""
    return ROLE_NAMES.get(role, role)


def _role(user: User) -> str:
    return user.role


def is_admin(user: User | None) -> bool:
    """是不是管理员。

    管理员有两种来源，缺一不可：
    - role='lead'（老口径，历史上管理员就是 lead，不回填数据也不影响）；
    - users.is_admin=True（新口径：**任何角色成员都可以被设为管理员** ——
      他是研发也好、验收也好，被设为管理员后就能管人员与空间，
      但流程里的角色（谁能提交验收、谁能判打回）不看这个标记）。
    """
    if user is None:
        return False
    return user.role == "lead" or bool(getattr(user, "is_admin", False))


def assert_is_admin(user: User, what: str = "这个操作") -> None:
    if not is_admin(user):
        raise PermissionDenied(
            f"只有管理员能{what}，你当前是{role_name(user.role)}"
        )


# ---------------------------------------------------------------------------
# 建卡片（= 建需求）：项目负责人 / 空间成员 / 管理员
# ---------------------------------------------------------------------------
def can_create_card(
    session: Session,
    user: User,
    project_id: str,
    space_id: str | None = None,
) -> bool:
    """能不能在这个项目下建一张卡片（卡片 = 需求，需求 : 卡片 = 1 : 1）。

    为什么不是「只有 PM」：
        卡片就是需求在看板上的那张脸，而看板卡片一直是**登录成员都能登记**
        的（日常 / 线上 / 客户来源）。以前建卡不碰需求，所以没权限问题；
        现在建卡会顺带建一条需求，如果沿用需求的 PM-only 口径，
        研发在看板上点「＋ 添加卡片」就直接 403 了 —— 那就把原来能用的路堵死了。
        所以这里按「能不能进这个空间」判：项目负责人、空间成员、管理员都行。
    """
    if is_admin(user):
        return True
    project = session.get(Project, project_id)
    if project is None:
        return False
    if project.pm_id and project.pm_id == user.id:
        return True
    # 被指派到这个项目的研发（不管项目属于哪个空间）
    assigned = session.execute(
        select(DevAssignment.id).where(
            DevAssignment.project_id == project_id,
            DevAssignment.dev_id == user.id,
            DevAssignment.ended_at.is_(None),
        )
    ).first()
    if assigned is not None:
        return True
    sp_id = space_id or project.space_id
    if not sp_id:
        return False
    # 空间成员：显式加进来的
    member = session.execute(
        select(SpaceMember.id).where(
            SpaceMember.space_id == sp_id, SpaceMember.user_id == user.id
        )
    ).first()
    if member is not None:
        return True
    # 空间里业务上参与过的人（老数据：项目是后建的，space_members 里只有创建者）
    involved = session.execute(
        select(DevAssignment.id)
        .join(Project, DevAssignment.project_id == Project.id)
        .where(Project.space_id == sp_id, DevAssignment.dev_id == user.id)
    ).first()
    return involved is not None


# ---------------------------------------------------------------------------
# 提交验收：研发（仅自己的 assignment）/ PM / lead
# ---------------------------------------------------------------------------
def can_submit_acceptance(user: User, assignment: DevAssignment, project: Project) -> bool:
    role = _role(user)
    if role == "lead":
        return True
    if role == "pm":
        return project.pm_id == user.id
    if role == "dev":
        return assignment.dev_id == user.id
    return False


# ---------------------------------------------------------------------------
# 判打回 / 判通过：只有验收人（qa）与 lead
# ---------------------------------------------------------------------------
def can_verdict(user: User) -> bool:
    return _role(user) in ("qa", "lead")


# ---------------------------------------------------------------------------
# 填责任归属：验收人首次填写，lead 可改（纠错）
# ---------------------------------------------------------------------------
def can_set_responsibility_first(user: User) -> bool:
    return _role(user) in ("qa", "lead")


def can_correct_responsibility(user: User) -> bool:
    """已经是填过的值，再改就要管理员纠错。

    管理员有两种来源：role='lead' 或 users.is_admin（任何角色都能被设为管理员，
    见 is_admin）。前端工单弹窗的「改这条记录」就按 is_admin 显隐，
    这里不能只看 role='lead'，否则被设为管理员的研发看得到按钮却会被 403 拒。
    """
    return is_admin(user)


# ---------------------------------------------------------------------------
# 改 rejected_at / verified_at：只有管理员，且必须走纠错留痕
# ---------------------------------------------------------------------------
def can_correct_timestamps(user: User) -> bool:
    return is_admin(user)


# ---------------------------------------------------------------------------
# 看团队层指标：PM / 验收人 / lead
# ---------------------------------------------------------------------------
def can_view_team_metrics(user: User) -> bool:
    return _role(user) in ("pm", "qa", "lead")


# ---------------------------------------------------------------------------
# 看个人事实清单：研发仅自己 / PM 所管项目 / 验收人 / lead
# ---------------------------------------------------------------------------
def can_view_personal_facts(viewer: User, target_dev: User, pm_project_ids: set[str] | None = None) -> bool:
    role = _role(viewer)
    if role == "lead":
        return True
    if role == "qa":
        return True
    if role == "dev":
        return viewer.id == target_dev.id
    if role == "pm":
        # PM 只能看自己管的项目里的研发；由调用方传入其项目集合
        return pm_project_ids is not None and len(pm_project_ids) > 0
    return False


def assert_can_submit(user: User, assignment: DevAssignment, project: Project) -> None:
    if not can_submit_acceptance(user, assignment, project):
        raise PermissionDenied("只有这个项目当前的负责人能提交验收")


def assert_can_verdict(user: User) -> None:
    if not can_verdict(user):
        raise PermissionDenied("只有验收人能判通过或打回")


def assert_can_correct_timestamps(user: User) -> None:
    if not can_correct_timestamps(user):
        raise PermissionDenied("只有管理员能改时间")


def assert_can_specify_timestamps(user: User, *values: object) -> None:
    """命令里「显式指定业绩时间戳」的校验：只有 lead 可以（矩阵 1.1）。

    resolved_at / verified_at 是修复时长 / 返工周期的输入，
    研发或验收人自己传一个时间 = 伪造口径，所以一律拒。
    没传值（命令自己取当前时间）不受影响。
    """
    if any(v is not None for v in values) and not can_correct_timestamps(user):
        raise PermissionDenied(
            "只有管理员能直接填写修好和验收时间"
        )

__all__ = [
    "PermissionDenied",
    "ROLE_NAMES",
    "role_name",
    "is_admin",
    "can_submit_acceptance",
    "can_verdict",
    "can_set_responsibility_first",
    "can_correct_responsibility",
    "can_correct_timestamps",
    "can_view_team_metrics",
    "can_view_personal_facts",
    "assert_can_submit",
    "assert_can_verdict",
    "assert_can_correct_timestamps",
    "assert_can_specify_timestamps",
    "assert_can_set_responsibility_first",
    "assert_can_correct_responsibility",
    "assert_can_view_team_metrics",
    "assert_can_view_personal_facts",
]


def assert_can_set_responsibility_first(user: User) -> None:
    if not can_set_responsibility_first(user):
        raise PermissionDenied("只有验收人能填这个问题该谁负责")


def assert_can_correct_responsibility(user: User) -> None:
    if not can_correct_responsibility(user):
        raise PermissionDenied("只有管理员能改「这个问题该谁负责」")


def assert_can_view_team_metrics(user: User) -> None:
    if not can_view_team_metrics(user):
        raise PermissionDenied("你看不了团队整体数据")


def assert_can_view_personal_facts(
    viewer: User, target_dev: User, pm_project_ids: set[str] | None = None
) -> None:
    if not can_view_personal_facts(viewer, target_dev, pm_project_ids):
        raise PermissionDenied(
            f"你看不了 {target_dev.name} 的记录"
        )
