"""纠错相关的 HTTP 端点：打回记录列表 + 两个纠错命令。

从 routes.py 拆出来的原因：routes.py 超过 500 行上限（工作守则），
而纠错是一个内聚的子域（lead 纠错 = 改业绩口径并留痕）。

包含：
    GET  /api/rejections                       打回记录列表（纠打回时间用）
    POST /api/commands/correct-follow-up/{id}  纠工单字段
    POST /api/commands/correct-rejection-time/{id}  纠打回时间
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import Project, Rejection, TestRound, User
from pmtool.services import commands as cmd
from pmtool.services import permissions as perm
from pmtool.services import names as names_svc

router = APIRouter(prefix="/api", tags=["corrections"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


# ---------------------------------------------------------------------------
# 打回记录列表
# ---------------------------------------------------------------------------
@router.get("/rejections")
def api_rejections(
    session: SessionDep,
    user: UserDep,
    project_id: str | None = None,
):
    """打回结论列表。

    lead 纠错要改 `rejections.rejected_at`（业绩字段），所以这个列表要给
    出 rejection_id + rejected_at + 所属轮次。普通用户也能看（打回结论
    本来就是公开事实），但只有 lead 能改。
    """
    q = session.query(Rejection).join(
        TestRound, TestRound.id == Rejection.test_round_id
    )
    if project_id:
        q = q.filter(TestRound.project_id == project_id)
    rows = q.order_by(Rejection.rejected_at.desc()).all()
    rounds = {r.id: r for r in session.query(TestRound).all()}
    names = names_svc.user_name_map(session, [r.rejected_by for r in rows if r.rejected_by])
    projects = names_svc.project_name_map(
        session,
        [rounds[r.test_round_id].project_id for r in rows if r.test_round_id in rounds],
    )
    out = []
    for r in rows:
        rnd = rounds.get(r.test_round_id)
        proj_id = rnd.project_id if rnd else None
        out.append(
            {
                "id": r.id,
                "round_id": r.test_round_id,
                "round_no": rnd.round_no if rnd else None,
                "project_id": proj_id,
                "project_name": projects.get(proj_id),
                "rejected_at": r.rejected_at.isoformat() if r.rejected_at else None,
                "rejected_by": r.rejected_by,
                "rejected_by_name": names.get(r.rejected_by),
                # 打回原因分类（口径表字段）：纠错页「打回时间纠错」表要能看
                "reason_category": r.reason_category,
                "summary": r.summary,
            }
        )
    return out


# ---------------------------------------------------------------------------
# 纠错命令（仅 lead，必须留痕）
# ---------------------------------------------------------------------------
class CorrectFollowUpIn(BaseModel):
    corrected_fields: dict = Field(default_factory=dict)
    reason: str = Field(min_length=1)


@router.post("/commands/correct-follow-up/{follow_up_id}")
def api_correct_follow_up(
    follow_up_id: str,
    body: CorrectFollowUpIn,
    session: SessionDep,
    user: UserDep,
):
    """lead 纠错：不覆盖原值，新记录 + superseded_by + 理由。"""
    try:
        res = cmd.correct_follow_up(
            session, user, follow_up_id, body.corrected_fields, body.reason
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "follow_up_id": res.follow_up_id,
        "superseded_by": res.superseded_by,
        "previous_id": res.previous_id,
        "corrected_fields": res.corrected_fields,
    }


class CorrectRejectionTimeIn(BaseModel):
    rejected_at: datetime
    reason: str = Field(min_length=1)


@router.post("/commands/correct-rejection-time/{rejection_id}")
def api_correct_rejection_time(
    rejection_id: str,
    body: CorrectRejectionTimeIn,
    session: SessionDep,
    user: UserDep,
):
    """lead 纠 rejection.rejected_at（带理由 + 审计）。"""
    try:
        res = cmd.correct_rejection_time(
            session, user, rejection_id, body.rejected_at, body.reason
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "rejection_id": res.rejection_id,
        "old_rejected_at": res.old_rejected_at.isoformat() if res.old_rejected_at else None,
        "new_rejected_at": res.new_rejected_at.isoformat(),
    }


__all__ = ["router"]
