"""测试执行记录（test_run）：登记一次测试执行 + 查询「测试了几次」。

原始需求原话：「测试了几次」是问验收轮次数还是执行次数？docs/01 §3.4
给了**双口径**：

    验收口径：项目 test_round 数（产品验收了几轮）
    执行口径：项目 test_run 数，按 type 分列（自测 N / 验收 M / 自动化 K）
    两者通过 test_run.round_id 关联：一轮验收里跑了 3 次执行，
    则「验收 1 轮、执行 3 次」

看板默认展示验收口径（docs/05 Q6 的默认结论），执行口径可展开。

**test_run 之前是死表**：模型建了、外键约束建了，但没有任何 API 与界面，
需求里的「测试了几次」在系统里完全查不出来。这个模块补上它。

权限（docs/01 §1.1 矩阵 + §2.5 的登记要求）：
    研发(dev)：登记「自测」——docs/01 明确写研发可「登记修复与自测」
    验收人(qa)/lead：登记「验收」「自动化」
    PM：不能登记（不是执行人）
    研发不能登记「验收」类型：那会虚增验收执行次数，污染执行口径
    研发只能挂到**自己被指派**的项目的轮次上
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, Project, TestRound, TestRun, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm

VALID_TYPES = ("自测", "验收", "自动化")

# 哪些角色能登记哪种类型
TYPE_ROLES: dict[str, tuple[str, ...]] = {
    "自测": ("dev", "qa", "lead"),
    "验收": ("qa", "lead"),
    "自动化": ("qa", "lead"),
}


class TestRunError(Exception):
    """测试执行登记错误（API 层转 400）。"""


class TestRunNotFound(TestRunError):
    """对象不存在（API 层转 404）。"""


@dataclass(frozen=True)
class TestRunResult:
    id: str
    round_id: str
    type: str
    runner_id: str | None
    at: datetime
    result: str | None
    evidence_url: str | None
    external_ref: str | None


def _to_result(t: TestRun) -> TestRunResult:
    return TestRunResult(
        id=t.id,
        round_id=t.round_id,
        type=t.type,
        runner_id=t.runner_id,
        at=t.at,
        result=t.result,
        evidence_url=t.evidence_url,
        external_ref=t.external_ref,
    )


# ---------------------------------------------------------------------------
# 权限
# ---------------------------------------------------------------------------
def assert_can_record(session: Session, actor: User, round_row: TestRound, run_type: str) -> None:
    """谁能在这轮上登记什么类型的测试执行。"""
    if run_type not in TYPE_ROLES:
        raise TestRunError(f"测试类型非法: {run_type}（只能 {'/'.join(VALID_TYPES)}）")
    if actor.role not in TYPE_ROLES[run_type]:
        raise perm.PermissionDenied(
            f"用户 {actor.name}({actor.role}) 无权登记「{run_type}」测试"
            f"（{run_type} 仅 {'/'.join(TYPE_ROLES[run_type])} 可登记）"
        )
    if actor.role == "dev":
        # 研发只能给自己被指派的项目登记自测
        asg = session.get(DevAssignment, round_row.assignment_id)
        if asg is None or asg.dev_id != actor.id:
            raise perm.PermissionDenied(
                f"用户 {actor.name} 无权在该项目登记测试（不是该项目的被指派研发）"
            )


# ---------------------------------------------------------------------------
# 登记一次测试执行
# ---------------------------------------------------------------------------
def record_test_run(
    session: Session,
    actor: User,
    round_id: str,
    run_type: str,
    result: str | None = None,
    evidence_url: str | None = None,
    external_ref: str | None = None,
    at: datetime | None = None,
) -> TestRunResult:
    """登记一次测试执行，挂到指定验收轮次。"""
    round_row = session.get(TestRound, round_id)
    if round_row is None:
        raise TestRunNotFound(f"验收轮次不存在: {round_id}")

    assert_can_record(session, actor, round_row, run_type)

    result = (result or "").strip() or None
    if result and len(result) > 32:
        raise TestRunError(f"结果说明过长（{len(result)} 字，上限 32）")

    evidence_url = (evidence_url or "").strip() or None
    if evidence_url and len(evidence_url) > 500:
        raise TestRunError(f"证据链接过长（{len(evidence_url)} 字，上限 500）")
    if evidence_url and not evidence_url.startswith(("http://", "https://")):
        raise TestRunError("证据链接必须是 http(s) 开头")

    external_ref = (external_ref or "").strip() or None
    if external_ref and len(external_ref) > 200:
        raise TestRunError(f"外部引用过长（{len(external_ref)} 字，上限 200）")

    run = TestRun(
        round_id=round_row.id,
        type=run_type,
        runner_id=actor.id,
        at=at or datetime.now(timezone.utc),
        result=result,
        evidence_url=evidence_url,
        external_ref=external_ref,
    )
    session.add(run)
    session.flush()

    audit_svc.record_changes(
        session,
        "test_run",
        run.id,
        {
            "round_id": (None, run.round_id),
            "type": (None, run.type),
            "result": (None, run.result),
        },
        actor.id,
    )
    return _to_result(run)


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------
def list_round_runs(session: Session, round_id: str) -> list[dict]:
    """某轮验收下的全部测试执行（按时间排）。

    带 runner_name（执行人名字）——前端列表直接显示，不用再查一次 users。
    """
    rows = (
        session.query(TestRun)
        .filter(TestRun.round_id == round_id)
        .order_by(TestRun.at, TestRun.id)
        .all()
    )
    out = []
    for t in rows:
        item = _to_result(t)
        runner = session.get(User, t.runner_id) if t.runner_id else None
        out.append(
            {
                "id": item.id,
                "round_id": item.round_id,
                "type": item.type,
                "runner_id": item.runner_id,
                "runner_name": runner.name if runner else None,
                "at": item.at.isoformat() if item.at else None,
                "result": item.result,
                "evidence_url": item.evidence_url,
                "external_ref": item.external_ref,
            }
        )
    return out


@dataclass(frozen=True)
class ProjectTestCounts:
    """项目的「测试了几次」双口径（docs/01 §3.4）。

    验收口径 rounds_total = test_round 数
    执行口径 runs_total = test_run 数，runs_by_type 按 type 分列
    """

    rounds_total: int
    runs_total: int
    runs_by_type: dict[str, int]


def project_test_counts(session: Session, project_id: str) -> ProjectTestCounts:
    """项目级双口径统计。"""
    rounds_total = (
        session.execute(
            select(func.count()).select_from(TestRound).where(TestRound.project_id == project_id)
        ).scalar_one()
        or 0
    )
    rows = session.execute(
        select(TestRun.type, func.count())
        .join(TestRound, TestRound.id == TestRun.round_id)
        .where(TestRound.project_id == project_id)
        .group_by(TestRun.type)
    ).all()
    by_type = {t: int(c) for t, c in rows}
    return ProjectTestCounts(
        rounds_total=int(rounds_total),
        runs_total=sum(by_type.values()),
        runs_by_type=by_type,
    )


def round_counts_map(session: Session, project_id: str) -> dict[str, dict]:
    """项目内每轮的「执行次数」映射：{round_id: {"total": n, "by_type": {...}}}。

    验收轮次 Tab 用它给每行显示「本轮跑了 N 次测试」。
    """
    rows = session.execute(
        select(TestRun.round_id, TestRun.type, func.count())
        .join(TestRound, TestRound.id == TestRun.round_id)
        .where(TestRound.project_id == project_id)
        .group_by(TestRun.round_id, TestRun.type)
    ).all()
    out: dict[str, dict] = {}
    for round_id, run_type, cnt in rows:
        item = out.setdefault(round_id, {"total": 0, "by_type": {}})
        item["total"] += int(cnt)
        item["by_type"][run_type] = int(cnt)
    return out


__all__ = [
    "TestRunError",
    "TestRunNotFound",
    "TestRunResult",
    "ProjectTestCounts",
    "VALID_TYPES",
    "TYPE_ROLES",
    "assert_can_record",
    "record_test_run",
    "list_round_runs",
    "project_test_counts",
    "round_counts_map",
]
