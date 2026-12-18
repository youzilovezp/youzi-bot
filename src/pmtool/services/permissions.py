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

from pmtool.models import DevAssignment, Project, User


class PermissionDenied(Exception):
    """越权。API 层转成 403。"""


ROLES = ("dev", "pm", "qa", "lead")


def _role(user: User) -> str:
    return user.role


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
    """已经是填过的值，再改就要 lead 纠错。"""
    return _role(user) == "lead"


# ---------------------------------------------------------------------------
# 改 rejected_at / verified_at：只有 lead，且必须走纠错留痕
# ---------------------------------------------------------------------------
def can_correct_timestamps(user: User) -> bool:
    return _role(user) == "lead"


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
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权提交该项目验收")


def assert_can_verdict(user: User) -> None:
    if not can_verdict(user):
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权判验收结论")


def assert_can_correct_timestamps(user: User) -> None:
    if not can_correct_timestamps(user):
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权改时间戳")


def assert_can_specify_timestamps(user: User, *values: object) -> None:
    """命令里「显式指定业绩时间戳」的校验：只有 lead 可以（矩阵 1.1）。

    resolved_at / verified_at 是修复时长 / 返工周期的输入，
    研发或验收人自己传一个时间 = 伪造口径，所以一律拒。
    没传值（命令自己取当前时间）不受影响。
    """
    if any(v is not None for v in values) and not can_correct_timestamps(user):
        raise PermissionDenied(
            f"用户 {user.name}({user.role}) 无权指定业绩时间戳"
            "（resolved_at / verified_at 仅 lead 可纠错）"
        )


__all__ = [
    "PermissionDenied",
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
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权首次填写责任归属")


def assert_can_correct_responsibility(user: User) -> None:
    if not can_correct_responsibility(user):
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权纠正责任归属")


def assert_can_view_team_metrics(user: User) -> None:
    if not can_view_team_metrics(user):
        raise PermissionDenied(f"用户 {user.name}({user.role}) 无权查看团队层指标")


def assert_can_view_personal_facts(
    viewer: User, target_dev: User, pm_project_ids: set[str] | None = None
) -> None:
    if not can_view_personal_facts(viewer, target_dev, pm_project_ids):
        raise PermissionDenied(
            f"用户 {viewer.name}({viewer.role}) 无权查看 {target_dev.name} 的业绩事实清单"
        )
