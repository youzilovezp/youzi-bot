"""看板与保存视图的 HTTP 端点（T5）。

挂载到 /api，与 routes.py 同一个 prefix 体系。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import SavedView, User
from pmtool.services import metrics as metrics_svc
from pmtool.services import permissions as perm

router = APIRouter(prefix="/api", tags=["dashboard"])

# 与 routes.py 一致：scope="function" 保证 commit 在响应发出前完成
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


def _parse_window(start: str | None, end: str | None) -> tuple[datetime, datetime]:
    """默认窗口：本季度（UTC）。"""
    now = datetime.now(timezone.utc)
    if start and end:
        try:
            s = datetime.fromisoformat(start)
            e = datetime.fromisoformat(end)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"时间格式错误: {exc}") from exc
        if s.tzinfo is None:
            s = s.replace(tzinfo=timezone.utc)
        if e.tzinfo is None:
            e = e.replace(tzinfo=timezone.utc)
        return s, e
    quarter_start_month = ((now.month - 1) // 3) * 3 + 1
    s = now.replace(
        month=quarter_start_month, day=1, hour=0, minute=0, second=0, microsecond=0
    )
    return s, now


# ---------------------------------------------------------------------------
# 团队层看板
# ---------------------------------------------------------------------------
@router.get("/metrics/team")
def api_team_metrics(
    session: SessionDep,
    user: UserDep,
    start: str | None = None,
    end: str | None = None,
):
    """团队层指标。只有 pm / qa / lead 能看（权限矩阵 1.1）。"""
    if not perm.can_view_team_metrics(user):
        raise HTTPException(status_code=403, detail="你看不了团队整体数据")
    s, e = _parse_window(start, end)
    return metrics_svc.team_metrics(session, s, e)


# ---------------------------------------------------------------------------
# 看板式任务统计（度量页）
# ---------------------------------------------------------------------------
@router.get("/metrics/tasks")
def api_task_stats(
    session: SessionDep,
    user: UserDep,
    days: int = 7,
    project_id: str | None = None,
):
    """工单统计：总数 / 已完成 / 未来 1 天内到期 / 已逾期 + 趋势 + 成员。

    全员可见：手上还有多少活、哪些逾期，是团队里每个人都要看的事实，
    不是只给管理层看的报表。
    """
    from pmtool.services import task_stats as stats_svc

    return stats_svc.task_stats(session, days=days, project_id=project_id)


# ---------------------------------------------------------------------------
# 需求统计（度量页「需求」页签）
# ---------------------------------------------------------------------------
@router.get("/metrics/requirements")
def api_requirement_stats(
    session: SessionDep,
    user: UserDep,
    project_id: str | None = None,
):
    """需求统计：处理时长 / 测试打回次数与率 / 打回问题数与均值。

    和工单的任务统计是两份数据（一个按需求、一个按工单），别混在一起。
    全员可见，与任务统计同一口径。
    """
    from pmtool.services import requirement_stats as req_stats_svc

    return req_stats_svc.requirement_stats(session, project_id=project_id)


# ---------------------------------------------------------------------------
# 个人层事实清单（无比率、无排名）
# ---------------------------------------------------------------------------
@router.get("/metrics/personal/{user_id}")
def api_personal_facts(
    user_id: str,
    session: SessionDep,
    user: UserDep,
    start: str | None = None,
    end: str | None = None,
):
    """个人层事实清单：dev 只能看自己，pm 看所管项目的人，qa/lead 可看。

    注意 PM 的「所管项目」不只是「能否看」的门禁，也是 payload 的过滤范围：
    研发同时接了多个 PM 的项目时，PM 甲只能看到自己管的那些项目的轮次与打回
    （审计员实测：只做门禁不做过滤 → 乙的机密项目从这份清单泄出）。
    """
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    # PM 能看的人 = 他管的项目里的 dev；同时能看的项目 = 他管的那些项目
    pm_project_ids: set[str] | None = None
    scope_project_ids: set[str] | None = None
    if user.role == "pm":
        from pmtool.models import DevAssignment, Project

        all_managed = set(
            session.execute(
                select(Project.id).where(Project.pm_id == user.id)
            ).scalars().all()
        )
        shared = set(
            session.execute(
                select(DevAssignment.project_id).where(
                    DevAssignment.dev_id == user_id,
                    DevAssignment.project_id.in_(all_managed),
                )
            ).scalars().all()
        )
        # 门禁：有共管项目才能看（否则 403）
        pm_project_ids = shared
        # 数据范围：一律只回他自己管的项目，多个 PM 的项目不会串到
        scope_project_ids = all_managed
    if not perm.can_view_personal_facts(user, target, pm_project_ids):
        raise HTTPException(status_code=403, detail="你看不了这个人的记录")
    s, e = _parse_window(start, end)
    try:
        return metrics_svc.personal_facts(
            session, user_id, s, e, project_ids=scope_project_ids
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# 保存视图
# ---------------------------------------------------------------------------
class SavedViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scope: str = Field(pattern="^(follow_up|project|metric)$")
    config: dict = Field(default_factory=dict)
    shared: bool = False


@router.get("/saved-views")
def api_list_saved_views(session: SessionDep, user: UserDep, scope: str | None = None):
    q = select(SavedView).where(
        (SavedView.owner_id == user.id) | (SavedView.shared.is_(True))
    )
    if scope:
        q = q.where(SavedView.scope == scope)
    rows = session.execute(q.order_by(SavedView.created_at)).scalars().all()
    return [
        {
            "id": v.id,
            "owner_id": v.owner_id,
            "name": v.name,
            "scope": v.scope,
            "config": v.config,
            "shared": v.shared,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }
        for v in rows
    ]


@router.post("/saved-views", status_code=201)
def api_create_saved_view(body: SavedViewIn, session: SessionDep, user: UserDep):
    """保存视图：筛选/分组/排序的命名快照（06-ui-reference 3.1）。"""
    exists = session.execute(
        select(SavedView).where(
            SavedView.owner_id == user.id, SavedView.name == body.name
        )
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="同名视图已存在")

    view = SavedView(
        owner_id=user.id,
        name=body.name,
        scope=body.scope,
        config=body.config,
        shared=body.shared,
    )
    session.add(view)
    session.flush()
    return {"id": view.id, "name": view.name, "scope": view.scope}


@router.delete("/saved-views/{view_id}", status_code=204)
def api_delete_saved_view(view_id: str, session: SessionDep, user: UserDep):
    """只有 owner 能删自己的保存视图。"""
    view = session.get(SavedView, view_id)
    if view is None:
        raise HTTPException(status_code=404, detail="视图不存在")
    if view.owner_id != user.id:
        raise HTTPException(status_code=403, detail="只能删除自己的保存视图")
    session.delete(view)
    return None
