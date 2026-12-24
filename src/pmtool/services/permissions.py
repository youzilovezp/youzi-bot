"""权限判定：角色 × 动作 × 数据范围矩阵。

对应 docs/01-solution-v2.md 1.1 的表格，但角色已经按 2026-12-24 的用户口径
改成四个：研发（dev）/ 测试（qa）/ 产品（product）/ 管理员（admin）。
没有「负责人（PM）」这个角色 —— 原来的 pm 其实就是产品，只是名字没说清。

| 动作 | 研发 | 测试 | 产品 | 管理员 |
|---|---|---|---|---|
| 提交验收（新建 test_round） | ✔ 仅自己 assignment | ✔ | ✔ | ✔ |
| 判打回 / 判通过 | — | ✔ | ✔ | ✔ |
| 填 / 改责任归属 | — | ✔ 首次 | ✔ 首次 | ✔ 纠错 |
| 改 rejected_at / verified_at | — | — | — | ✔ 仅纠错并留痕 |
| 看团队层指标 | — | — | ✔ | ✔ |
| 看个人事实清单 | ✔ 仅自己 | ✔ | ✔ | ✔ |
| 建项目 / 指派研发 | — | — | — | ✔ |
| 看空间（只读） | — | — | ✔ | ✔ |

菜单可见性是**另一件事**，在 frontend/src/menuMatrix.js 里；
这里只管「API 允许不允许」。

设计要点：这是「谁能做什么」的业务规则，**不放在状态机里**（状态机只管转移合法性）。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, Project, ProjectMember, SpaceMember, User


class PermissionDenied(Exception):
    """越权。API 层转成 403。"""


ROLES = ("dev", "qa", "product", "admin")

# 角色代码 → 界面上说给人听的说法。
# 错误提示里直接写「仅 admin 可纠错」对不熟悉内部角色代码的人零信息量。
ROLE_NAMES: dict[str, str] = {
    "dev": "研发",
    "qa": "测试",
    "product": "产品",
    "admin": "管理员",
}


def role_name(role: str) -> str:
    """角色代码 → 人话；未知角色回退到原值（不猜）。"""
    return ROLE_NAMES.get(role, role)


def _role(user: User) -> str:
    return user.role


def is_admin(user: User | None) -> bool:
    """是不是管理员。

    管理员有两种来源，缺一不可：
    - role='admin'（管理员这个角色本身就是管理员）；
    - users.is_admin=True（**任何角色成员都可以被设为管理员** ——
      他是研发也好、测试也好，被设为管理员后就能管人员与空间，
      但流程里的角色（谁能提交验收、谁能判打回）不看这个标记）。
    """
    if user is None:
        return False
    return user.role == "admin" or bool(getattr(user, "is_admin", False))


def assert_is_admin(user: User, what: str = "这个操作") -> None:
    if not is_admin(user):
        raise PermissionDenied(
            f"只有管理员能{what}，你当前是{role_name(user.role)}"
        )


# ---------------------------------------------------------------------------
# 项目级角色（权限随项目走）
# ---------------------------------------------------------------------------
def project_role(session: Session, project_id: str, user_id: str) -> str | None:
    """这个人在这个项目里的角色；不是这个项目的人返回 None。

    项目级角色**优先于**全局角色：
    全局角色是「你是谁」，项目级角色是「在这个项目里你是什么身份」。
    同一个人在 A 项目是主责研发、在 B 项目是验收人 —— 这是项目级角色才表达得了的。
    """
    row = session.execute(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    return row[0] if row else None


def effective_project_roles(
    session: Session, project_id: str, user_id: str
) -> set[str]:
    """这个人在这个项目里的**全部**角色。

    一个人在一个项目里可能既是项目级成员（product），又是被指派的研发（dev）。
    两个都要留着：产品能管需求、研发能提验收，两件事不冲突。
    """
    roles: set[str] = set()
    pr = project_role(session, project_id, user_id)
    if pr:
        roles.add(pr)
    assigned = session.execute(
        select(DevAssignment.id).where(
            DevAssignment.project_id == project_id,
            DevAssignment.dev_id == user_id,
            DevAssignment.ended_at.is_(None),
        )
    ).first()
    if assigned is not None:
        roles.add("dev")
    return roles


def project_capable(
    session: Session,
    user: User,
    project_id: str | None,
    global_roles: set[str],
) -> bool:
    """这个人在**指定项目**里能不能做某件流程上的事。

    规则（2026-12-24「权限随项目走」）：
        项目级角色**覆盖**全局角色 —— 一个人在 A 项目是测试，在 B 项目是研发，
        他在 A 项目能判结论、在 B 项目不能。
        项目级角色只在**项目内**的流程能力上覆盖：
            - 他是本项目的 project_members 成员 → 用 project_members.role 判；
            - 他不是本项目成员 → 回落全局角色。
        管理员不受限（role=admin 或 is_admin 标记）：管理员在哪个项目都是管理员，
        这是「管人管空间纠错」的性质，不是流程里的位置。

    为什么不能只看全局角色：
        只看全局角色，项目级角色那张表就只是个摆设 ——
        记下来的身份不参与任何判定，换个项目还是同一套权限，
        「权限随项目走」这句话就是假的。

    为什么不是「项目级角色与全局角色取并集」：
        取并集等于全局角色永远赢 —— 一个全局测试在项目里被标成研发，
        他照样能判这个项目的结论。管理员把某人设成项目内研发，
        意思就是「这个项目里他归研发管」，取并集会让这个设置完全无效。
        所以是**替换**，不是叠加。
    """
    if is_admin(user):
        return True
    if not project_id:
        # 没有项目上下文的判定（例如团队层指标、个人事实清单）只能看全局角色。
        return _role(user) in global_roles
    pr = project_role(session, project_id, user.id)
    if pr:
        # 本项目里有明确身份 → 用它
        return pr in global_roles
    # 不是本项目成员 → 回落全局角色
    return _role(user) in global_roles


# ---------------------------------------------------------------------------
# 建卡片（= 建需求）：项目成员 / 被指派研发 / 管理员
# ---------------------------------------------------------------------------
def can_create_card(
    session: Session,
    user: User,
    project_id: str,
    space_id: str | None = None,
) -> bool:
    """能不能在这个项目下建一张卡片（卡片 = 需求，需求 : 卡片 = 1 : 1）。

    为什么不是「只有产品」：
        卡片就是需求在看板上的那张脸，而看板卡片一直是**登录成员都能登记**
        的（日常 / 线上 / 客户来源）。以前建卡不碰需求，所以没权限问题；
        现在建卡会顺带建一条需求，如果沿用需求的 PM-only 口径，
        研发在看板上点「＋ 添加卡片」就直接 403 了 —— 那就把原来能用的路堵死了。
        所以这里按「能不能进这个项目」判：项目成员、被指派研发、管理员都行。
    """
    if is_admin(user):
        return True
    project = session.get(Project, project_id)
    if project is None:
        return False
    if project.pm_id and project.pm_id == user.id:
        return True
    # 项目级成员：权限随项目走
    if project_role(session, project_id, user.id):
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
# 提交验收：研发（仅自己的 assignment）/ 测试 / 产品 / 管理员
# ---------------------------------------------------------------------------
def can_submit_acceptance(
    session: Session,
    user: User,
    assignment: DevAssignment,
    project: Project,
) -> bool:
    """能不能提交验收。

    项目级角色优先（同 project_capable）：
        本项目里被标成 qa/product/admin 的人能提交；
        本项目里被标成 dev 的人**只能提交自己的 assignment**。

    全局角色在「不是本项目成员」时仍然生效（回落）。
    """
    if project.id:
        pr = project_role(session, project.id, user.id)
        if pr:
            if pr in ("qa", "product", "admin"):
                return True
            if pr == "dev":
                return assignment.dev_id == user.id
            return False
    # 不是本项目成员 → 回落全局角色
    role = _role(user)
    if role in ("qa", "product", "admin"):
        return True
    if role == "dev":
        return assignment.dev_id == user.id
    return False


# ---------------------------------------------------------------------------
# 判打回 / 判通过：测试 / 产品 / 管理员
# ---------------------------------------------------------------------------
def can_verdict(
    session: Session, user: User, project_id: str | None = None
) -> bool:
    """能不能判打回 / 判通过。

    **只看角色，不看 is_admin**：管理员标记给的是「管人、管空间、纠错」的权限，
    不是流程里的位置。被设为管理员的研发仍然不能判结论 ——
    否则「角色」和「管理员」就混成一件事，流程责任就说不清了。

    项目级角色优先（给了 project_id 时）：本项目里被标成 qa/product 的人能判，
    被标成 dev 的人不能 —— 这才是「权限随项目走」。
    """
    if project_id:
        pr = project_role(session, project_id, user.id)
        if pr:
            return pr in ("qa", "product", "admin")
    return _role(user) in ("qa", "product", "admin")


# ---------------------------------------------------------------------------
# 填责任归属：测试/产品首次填写，管理员可改（纠错）
# ---------------------------------------------------------------------------
def can_set_responsibility_first(
    session: Session, user: User, project_id: str | None = None
) -> bool:
    """能不能首次填「这个问题该谁负责」。按角色，不看 is_admin（同 can_verdict）。

    项目级角色优先（给了 project_id 时），同 can_verdict。
    """
    if project_id:
        pr = project_role(session, project_id, user.id)
        if pr:
            return pr in ("qa", "product", "admin")
    return _role(user) in ("qa", "product", "admin")


def can_correct_responsibility(user: User) -> bool:
    """已经是填过的值，再改就要管理员纠错。

    管理员有两种来源：role='admin' 或 users.is_admin（任何角色都能被设为管理员，
    见 is_admin）。前端工单弹窗的「改这条记录」就按 is_admin 显隐，
    这里不能只看 role='admin'，否则被设为管理员的研发看得到按钮却会被 403 拒。
    """
    return is_admin(user)


# ---------------------------------------------------------------------------
# 改 rejected_at / verified_at：只有管理员，且必须走纠错留痕
# ---------------------------------------------------------------------------
def can_correct_timestamps(user: User) -> bool:
    return is_admin(user)


# ---------------------------------------------------------------------------
# 看团队层指标：产品 / 管理员
# ---------------------------------------------------------------------------
def can_view_team_metrics(user: User) -> bool:
    """能不能看团队层指标。按角色，不看 is_admin（同 can_verdict）。"""
    return _role(user) in ("product", "admin")


# ---------------------------------------------------------------------------
# 看空间：产品只读可见，管理员能管
# ---------------------------------------------------------------------------
def can_view_spaces(user: User) -> bool:
    """能不能看到空间列表。

    产品对空间是**只读可见**（能看到有哪些空间、里面有哪些项目），
    但加人删空间这些写操作仍然只有管理员能做 —— 见 assert_is_admin。

    管理员标记**能**解锁空间：标记给的权限里就包含「管空间」，
    而写接口的门禁是 assert_is_admin（含标记）。所以读接口也必须认标记 ——
    否则会出现「能建空间却看不到空间」的自相矛盾。
    """
    return is_admin(user) or _role(user) in ("product", "admin")


# ---------------------------------------------------------------------------
# 看个人事实清单：研发仅自己 / 测试 / 产品 / 管理员
# ---------------------------------------------------------------------------
def can_view_personal_facts(
    viewer: User, target_dev: User, pm_project_ids: set[str] | None = None
) -> bool:
    role = _role(viewer)
    if role == "admin":
        return True
    if role == "qa":
        return True
    if role == "dev":
        return viewer.id == target_dev.id
    if role == "product":
        # 产品只能看「所管项目」里的人；由调用方传入其项目集合。
        # 为什么保留这个范围：审计员实测过泄露路径 ——
        # 只做「有无共管项目」的门禁、不过滤 payload，
        # 于是别人管的项目的名称、轮次、打回问题全出现在响应里。
        return pm_project_ids is not None and len(pm_project_ids) > 0
    return False


def assert_can_submit(
    session: Session, user: User, assignment: DevAssignment, project: Project
) -> None:
    if not can_submit_acceptance(session, user, assignment, project):
        raise PermissionDenied("只有被指派的研发、测试、产品或管理员能提交验收")


def assert_can_verdict(
    session: Session, user: User, project_id: str | None = None
) -> None:
    if not can_verdict(session, user, project_id):
        raise PermissionDenied("只有测试、产品或管理员能判通过或打回")


def assert_can_correct_timestamps(user: User) -> None:
    if not can_correct_timestamps(user):
        raise PermissionDenied("只有管理员能改时间")


def assert_can_specify_timestamps(user: User, *values: object) -> None:
    """命令里「显式指定业绩时间戳」的校验：只有管理员可以（矩阵 1.1）。

    resolved_at / verified_at 是修复时长 / 返工周期的输入，
    研发或测试自己传一个时间 = 伪造口径，所以一律拒。
    没传值（命令自己取当前时间）不受影响。
    """
    if any(v is not None for v in values) and not can_correct_timestamps(user):
        raise PermissionDenied(
            "只有管理员能直接填写修好和验收时间"
        )


def assert_can_set_responsibility_first(
    session: Session, user: User, project_id: str | None = None
) -> None:
    if not can_set_responsibility_first(session, user, project_id):
        raise PermissionDenied("只有测试、产品或管理员能填这个问题该谁负责")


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


__all__ = [
    "PermissionDenied",
    "ROLES",
    "ROLE_NAMES",
    "role_name",
    "is_admin",
    "project_role",
    "effective_project_roles",
    "project_capable",
    "can_create_card",
    "can_submit_acceptance",
    "can_verdict",
    "can_set_responsibility_first",
    "can_correct_responsibility",
    "can_correct_timestamps",
    "can_view_team_metrics",
    "can_view_spaces",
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
